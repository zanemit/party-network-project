import yaml
import requests
from bs4 import BeautifulSoup
import re
import json
from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np
import ast
from urllib.parse import unquote
from html import unescape

def fetch_sitting_urls(ROOT, headers):
    """
    fetches Saeima sitting URLs and dates
    """
    # load config
    with open(ROOT/"config.yaml", "r", encoding='utf-8') as f:
       config = yaml.safe_load(f) 

    # fetch saeima meetings
    base_url = config['urls']['TRANSCRIPT_BASE_URL']
    base_response = requests.get(base_url, headers=headers)
    if base_response.status_code==200:
        soup = BeautifulSoup(base_response.text, "html.parser")
        div_text = soup.find("div", class_="viewHolderText").get_text(strip=True)
        
        # split by new line
        lines = [line.strip() for line in div_text.split("\n") if line.strip()]
        
        pattern = re.compile(r'dCC\((.*?)\)')
        
        meeting_urls = []; dates = []
        for line in lines:
            match = pattern.search(line)
            if match:
                args = [x.strip().strip('"') for x in match.group(1).split(",")]
                if len(args)!=7:
                    raise ValueError(f"Length of args is not 7! Line: {line}")
                year = int(args[1])
                month = int(args[2])
                day = args[3]
                if  '/' in day: # meeting spans across multiple dates
                    day_split = day.split('/')
                    if int(day_split[0].strip())>int(day_split[1].strip()):
                        day = int(day_split[1].strip())
                    else:
                        day = int(day_split[0].strip())
                else:
                    day = int(day)
                
                url_appendix = args[-1]
                
                meeting_urls.append(f"{config['urls']['TRANSCRIPT_URL']}{url_appendix}")
                dates.append(datetime(year, month, day))

    meeting_df = pd.DataFrame(zip(dates, meeting_urls), columns=['date', 'meeting_url'])  
    meeting_df = meeting_df.drop_duplicates('meeting_url', keep='first').reset_index(drop=True)     

    data_dir = ROOT/"data"
    if not data_dir.exists():
        data_dir.mkdir()

    meeting_df.to_csv(ROOT/config["data"]["MEETING_URL_PATH"], index=False) 

def fetch_vote_urls(ROOT, headers):
    """
    uses the output df from `fetch_sitting_urls` as input

    returns a df with meeting urls from meeting_df and urls of specific votes
    """
    # load config
    with open(ROOT/"config.yaml", "r", encoding='utf-8') as f:
       config = yaml.safe_load(f) 

    meeting_df = pd.read_csv(ROOT/config["data"]["MEETING_URL_PATH"])

    vote_urls = []; meeting_urls = []; 
    for idx, row in meeting_df.iterrows():
        meeting_response = requests.get(row['meeting_url'], headers=headers)
        if meeting_response.status_code==200:
            print(f"Meeting id: {idx+1}/{meeting_df.shape[0]}...")
            soup = BeautifulSoup(meeting_response.text, "html.parser")
            div_text = soup.find("div", class_="viewHolderText").get_text(strip=True)
            
            # split by new line
            lines = [line.strip() for line in div_text.split("\n") if line.strip()]
            
            pattern = re.compile(r'addVotesLink\((.*?)\)')
            for line in lines:
                match = pattern.search(line)
                if match:
                    args = [x.strip().strip('"') for x in match.group(1).split(",")]
                    url_appendix = args[1]
                    vote_urls.append(f"{config['urls']['VOTING_URL']}/0/{url_appendix}?OpenDocument")
                    meeting_urls.append(row['meeting_url'])

    vote_df = pd.DataFrame(zip(meeting_urls, vote_urls), columns=['meeting_url', 'vote_url'])
    vote_df = vote_df.drop_duplicates('vote_url')
    vote_df = meeting_df.merge(vote_df, on='meeting_url', how='right') 

    vote_df.to_csv(ROOT/config["data"]["VOTE_URL_PATH"], index=False) 

def extract_votes_by_MP(ROOT, headers):
    """
    uses the output df from `fetch_vote_urls` as input

    returns:
        df_votes_combined (MP x date/vote-title)
        df_partymask_combined (MP x data/vote-title)
    """
    # load config
    with open(ROOT/"config.yaml", "r", encoding='utf-8') as f:
       config = yaml.safe_load(f)   

    vote_df = pd.read_csv(ROOT/config["data"]["VOTE_URL_PATH"])      
        
    vote_dfs = []
    party_dfs = []
    for idx, row in vote_df.iterrows():
        if (idx+1)%100==0:
            print(f"Processing {idx+1}/{vote_df.shape[0]}...")
        response = requests.get(row['vote_url'], headers=headers) 
        
        if response.status_code==200:
            
            match = re.search(r'var voteFullListByNames\s*=\s*(\[[^\]]*\])', response.text)
            if match:
                match_title = re.search(r'Balso.*?<b>(.*?)</b>', response.text)
                if match_title:
                    title = unescape(match_title.group(1))
                    if title=='Deputātu klātbūtnes reģistrācija':
                        continue
                    
                list_str = match.group(1)
            
                vote_list = ast.literal_eval(list_str)
                if vote_list==['']: # empty voter list like for https://titania.saeima.lv/LIVS14/SaeimaLIVS2_DK.nsf/0/628C67C2DD0D77B3C22589C000450102?OpenDocument
                    continue
                vote_list = [unquote(x).replace("¤", " ") for x in vote_list]
                
                names = [' '.join(item.split(' ')[:-2]).split('. ')[-1].strip() for item in vote_list]
                parties = [item.split(' ')[-2].strip() if len(item.split(' ')[-2].strip())>0 else 'Neatkarīgs'  for item in vote_list ]
                votes = [unescape(item.split(' ')[-1].strip()) for item in vote_list]
                    
        all_votes_df = pd.DataFrame(
            votes,
            index=names,
            columns=pd.MultiIndex.from_tuples([(row['date'], title)])
        )
        vote_dfs.append(all_votes_df)
        
        party_mask_df = pd.DataFrame(
            parties,
            index=names,
            columns=pd.MultiIndex.from_tuples([(row['date'], title)])
        )
        party_dfs.append(party_mask_df)

    df_votes_combined_total = pd.concat(vote_dfs, axis=1)
    df_partymask_combined_total = pd.concat(party_dfs, axis=1)

    # prevent loss of NA
    df_partymask_combined_total = df_partymask_combined_total.replace({"NA": "Nacionāļi"})

    df_votes_combined_total.to_csv(ROOT/config["data"]["VOTES_PATH"], index=True)
    df_partymask_combined_total.to_csv(ROOT/config["data"]["PARTY_MASK_PATH"], index=True)

def encode_votes(ROOT):
    """
    updates df_votes_combined.csv and df_partymask_combined.csv,
    removing registrations 
    and encoding votes as +1 (Par), 0 (Atturas, Nebalsoja), -1 (Pret)
    """
    # load config
    with open(ROOT/"config.yaml", "r", encoding='utf-8') as f:
       config = yaml.safe_load(f)  

    # load votes 
    df_votes_combined = pd.read_csv(ROOT/config["data"]["VOTES_PATH"], header=[0,1], index_col=0, low_memory=False)
    df_partymask_combined = pd.read_csv(ROOT/config["data"]["PARTY_MASK_PATH"], header=[0,1], index_col=0, low_memory=False)
        
    # remove cols with registration
    mask_registration = df_votes_combined.apply(lambda col: col.str.contains('Reģistrējies').any())
    print(df_votes_combined.shape, df_partymask_combined.shape)
    df_votes_combined = df_votes_combined.loc[:, ~mask_registration].copy() 
    df_partymask_combined = df_partymask_combined.loc[:, ~mask_registration].copy()     

    # encode:
    # Pret: -1
    # Par: 1
    # Atturas / Nebalsoja  : 0 (kartītes izraušana nav uztverama)
    # will later replace legitimate absences (e.g. for ex-MPs) with nans
    vote_encoding_dict = {
        'Pret': -1,
        'Par': 1,
        'Atturas' :0,
        'Nebalsoja' : 0 
        }
    df_votes_combined = df_votes_combined.replace(vote_encoding_dict)#.fillna(0)

    # update the tables
    df_votes_combined.to_csv(ROOT/config["data"]["VOTES_PATH"], index=True)
    df_partymask_combined.to_csv(ROOT/config["data"]["PARTY_MASK_PATH"], index=True)

def handle_MP_terms(ROOT, headers):
    """
    fetches information about MP terms and replaces dates outside of their terms
    with nans
    """
    # load config
    with open(ROOT/"config.yaml", "r", encoding='utf-8') as f:
       config = yaml.safe_load(f) 

    # deal with parliamentarians who have not served the full term
    url_deputies_base = config['urls']['MP_TERMS_URL']
    response_deputies = requests.get(url_deputies_base, headers=headers)

    # get the urls containing info about deputies
    link_strings = [
        "Saņēmuši mandātus uz laiku", 
        "nolikuši mandātus uz laiku", 
        "izbeigušās deputāta pilnvaras"
        ]
    urls_for_dep_info = {}
    if response_deputies.status_code==200:
        soup = BeautifulSoup(response_deputies.text, "html.parser")
        divs = soup.find_all("div")
        
        for link_str in link_strings:
            for div in divs:
                script = div.find("script")
            
                if script and script.string:
                    if link_str in script.string:
            
                        link = div.find("a")
            
                        print(f"{link_str} -- FOUND!")
                        urls_for_dep_info[link_str] = f"{config['urls']['MAIN_BASE_URL']}{link['href']}"

    rows = []
    for link_str, url in urls_for_dep_info.items():
        response_tmp = requests.get(url, headers=headers)
        if response_tmp.status_code==200:
            soup = BeautifulSoup(response_tmp.text, "html.parser")
            div_text_1 = soup.find("div", class_="viewHolderText").get_text(strip=True)
            lines = [line.strip() for line in div_text_1.split("\n") if line.strip()]
            for line in lines:
                match = re.search(r'drawMand\((\{.*\})\);', line)
                if match:
                    obj_text = match.group(1) # access what's inside the pattern brackets (\{.*\})

                    # takes a JS object like {sname:"Jātnieks",name:"Arnolds"} and
                    # adds quotes around the keys to make it a proper python dict
                    obj_text = re.sub(r'(\w+):', r'"\1":', obj_text)
                
                    data = json.loads(obj_text) # returns a dict
                    
                    rows.append({
                        "Name": f"{data.get('sname')} {data.get('name')}",
                        "Start_date": data.get("dtF"),
                        "End_date": data.get("dtT"),
                        "Subset": link_str
                    })
                    print(f"({link_str}) Appending {data.get('sname')} {data.get('name')} from viewHolderText...")
                    
            
            # also extract information from the collapsed section...
            scripts = soup.find_all("script")
            for script in scripts:
                if script.string and "drawMand(" in script.string:
                    matches = re.findall(
                        r'drawMand\((\{.*?\})\);',
                        script.string,
                        flags=re.DOTALL
                    )
                
                    for obj_text in matches:
                        obj_text = re.sub(r'(\w+):', r'"\1":', obj_text)
                    
                        data = json.loads(obj_text) # returns a dict
                        rows.append({
                            "Name": f"{data.get('sname').strip()} {data.get('name').strip()}",
                            "Start_date": data.get("dtF"),
                            "End_date": data.get("dtT"),
                            "Subset": link_str
                        })
                        print(f"({link_str}) Appending {data.get('sname')} {data.get('name')} from script...")
                        
    
    # load votes
    df_votes_combined = pd.read_csv(ROOT/config["data"]["VOTES_PATH"], header=[0,1], index_col=0, low_memory=False)
    dates_for_masking = pd.to_datetime(df_votes_combined.columns.get_level_values(0))
            
    df_exceptions = pd.DataFrame(rows) 
    for col in ['Start_date', 'End_date']:
        df_exceptions[col] =  pd.to_datetime(df_exceptions[col], format="%d.%m.%Y")
    for name in df_exceptions['Name'].unique():
        sub = df_exceptions[df_exceptions['Name']==name].sort_values('Start_date').copy()  
        
        if sub['Subset'].iloc[0] in ["Saņēmuši mandātus uz laiku"]:
            date_mask = np.array([False]*df_votes_combined.shape[1])
        else:
            date_mask = np.array([True]*df_votes_combined.shape[1])
            
        for _, row in sub.iterrows():
            end_date = row['End_date'] if not pd.isna(row['End_date']) else dates_for_masking.max()
            modification_mask = (dates_for_masking>=row['Start_date'])&(dates_for_masking<=end_date)

            if row['Subset'] in ["Saņēmuši mandātus uz laiku"]:
                date_mask[modification_mask] = True
            else:
                date_mask[modification_mask] = False
        
        dates_to_keep = [f"{d} 00:00:00" for d in dates_for_masking[date_mask].astype(str)]
        dates_to_nan = np.setdiff1d(df_votes_combined.columns.levels[0], dates_to_keep)
        df_votes_combined.loc[
            row['Name'],
            dates_to_nan
            ] = np.nan

    # update the table
    df_votes_combined.to_csv(ROOT/config["data"]["VOTES_PATH"], index=True)

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent
    headers = {  
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"   
        }
    fetch_sitting_urls(ROOT, headers)
    fetch_vote_urls(ROOT, headers)
    extract_votes_by_MP(ROOT, headers)
    encode_votes(ROOT)
    handle_MP_terms(ROOT, headers)