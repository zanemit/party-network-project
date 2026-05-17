import yaml
import argparse
from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np
import json
from statistics import mode
from collections import defaultdict

import networkx as nx
from networkx.algorithms.community import greedy_modularity_communities
from networkx.algorithms.community.quality import modularity

def keep_N_vals_in_arr(arr, N_list):
    """
    arr: pandas series
    N (int): number of values to keep
    """
    N = N_list[arr.name]
    keep_idx = arr.nlargest(N).index
    
    return arr.where(arr.index.isin(keep_idx), np.nan)

def prune_correlations(cross_corr, method='similarity_threshold', similarity_threshold=0.7,
                       percentage_connections=0.05):
    """
    cross_corr: df that is symmetric across the diagonal
    method: if 'similarity_threshold', use similarity_threshold to keep only correlations
            above a threshold
            if 'percentage_connections', use percentage_connections to keep a % of the strongest
            connections for each person
    """
    np.fill_diagonal( cross_corr.to_numpy().copy(), np.nan)

    if method=='percentage_connections':
        connections_counts = ((~cross_corr.isna()).sum(axis=1)*percentage_connections).astype(int)
        cross_corr_filtered = cross_corr.apply(keep_N_vals_in_arr, axis=1, N_list=connections_counts)

        # mirror values across the diagonal (useful for edge selection)
        cross_corr_filtered = (cross_corr_filtered.combine_first(cross_corr_filtered.T)) 
    
    elif method=='similarity_threshold':
        cross_corr_filtered = cross_corr[cross_corr>similarity_threshold].copy()

    else:
        raise ValueError("Invalid method supplied! Valid options: 'similarity_threshold' and 'percentages_connections'")

    return cross_corr_filtered

def get_edges(cross_corr):
    # encode names as numbers
    name_to_idx = {name: i for i, name in enumerate(cross_corr.index)}
    idx_to_name = {i: name for name, i in name_to_idx.items()}

    cross_corr_encoded = cross_corr.copy()
    cross_corr_encoded.index = [name_to_idx[name] for name in cross_corr_encoded.index]
    cross_corr_encoded.columns = [name_to_idx[name] for name in cross_corr_encoded.columns]

    below_diag_mask = pd.DataFrame(np.tril(np.ones_like(cross_corr_encoded, dtype=bool), k=-1),
                            index=cross_corr_encoded.index, columns=cross_corr_encoded.columns)

    edge_i, edge_j = np.where(~cross_corr_encoded[below_diag_mask].isna())
    edges = [(i,j, cross_corr_encoded.loc[i,j]) for i,j in zip(edge_i, edge_j)]

    return edges, name_to_idx, idx_to_name

def get_time_window(df, start_date, end_date):
    """
    df: should be the voting df with -1, 0, 1
    dates should be in format "%d.%m.%Y"
    """
    dates_for_masking = pd.to_datetime(df.columns.get_level_values(0))  
    start_date = pd.to_datetime(start_date)
    end_date = pd.to_datetime(end_date)
    dates_to_keep = dates_for_masking[
        (dates_for_masking>=start_date)&(dates_for_masking<=end_date)
        ].astype(str)
    
    # return the dates formatted as level 0 in cross_corr df
    return [f"{d} 00:00:00" for d in dates_to_keep]

def get_cross_correlation(df):
    cross_corr = df.copy().T.corr()

    valid = (df.notna().any(axis=1)) & (df.ne(0).any(axis=1)) # ignore all-nan rows
    # make correlation = 1 when two rows are identical
    for i in df.index:
        for j in df.index:
            if valid[i] and valid[j]:
                if df.loc[i].equals(df.loc[j]):
                    cross_corr.loc[i, j] = 1
    return cross_corr

def get_edge_turnover(edges_new, edges_prev):
    edges_all = set(edges_new.keys()).union(edges_prev.keys())
    numerator = 0
    for edge in edges_all:
        wt_new = edges_new.get(edge, 0)
        wt_prev = edges_prev.get(edge, 0)
        numerator += abs(wt_new - wt_prev)

    denominator = np.sum(abs(np.array(list(edges_new.values())))) +\
                np.sum(abs(np.array(list(edges_prev.values()))))
    turnover = numerator/denominator
    
    return turnover

def process_networks(ROOT, method='percentage_connections',
                similarity_threshold=0.7, percentage_connections=0.05):     
    # load config
    with open(ROOT/"config.yaml", "r", encoding='utf-8') as f:
        config = yaml.safe_load(f) 

    # load votes
    df_votes_combined = pd.read_csv(ROOT/config["data"]["VOTES_PATH"], header=[0,1], index_col=0, low_memory=False)
    df_partymask_combined = pd.read_csv(ROOT/config["data"]["PARTY_MASK_PATH"], header=[0,1], index_col=0, low_memory=False)

    # loop over year-month combinations
    dates_for_masking = pd.to_datetime(df_votes_combined.columns.get_level_values(0)) 
    yearmonths = dates_for_masking.to_period("M").unique().sort_values()


    coalition1 = ['AS','JV', 'Nacionāļi']
    coalition2 = ['ZZS','JV', 'PRO']
    
    modularity_list = []
    networks_dict = {}
    edge_weighted_turnover_list = []
    mp_party_corr_list = defaultdict(lambda: defaultdict(list)) #nested!
    coalition_cohesion_list = defaultdict(list)
    edges_prev = None
    for idx, ym in enumerate(yearmonths):
        print(f"Processing {ym}...")
        dates_to_keep= dates_for_masking[dates_for_masking.to_period("M") == ym].astype(str)
        # dates_to_keep = [f"{d} 00:00:00" for d in dates_to_keep]

        df_votes_subset = df_votes_combined.loc[:, np.unique(dates_to_keep)].copy()
        cross_corr = get_cross_correlation(df_votes_subset.copy())
       
        # compute parties for each MP
        partymask_sub = df_partymask_combined.loc[:, np.unique(dates_to_keep)].copy()
        parties = partymask_sub.apply(lambda row: mode(row.dropna()) if len(row.dropna())>0 else np.nan, axis=1)
        
        # ----------------- VISUALISATION -----------------
        # GET THRESHOLDED NETWORK FOR VISUALISATION
        cross_corr_filtered_vis = prune_correlations(
                        cross_corr, method=method, 
                        similarity_threshold=similarity_threshold,
                        percentage_connections=percentage_connections) 
        _, network_info, _ = get_network(cross_corr_filtered_vis, parties, party_clrs=config['party_clrs'])

        # NETWORK INFO
        networks_dict[str(ym)] = network_info


        # ----------------- MODULARITY -----------------
        # GET LIGHTLY THRESHOLDED NETWORK FOR COMPUTATION
        cross_corr_filtered_modularity = prune_correlations(
                        cross_corr, method='similarity_threshold', 
                        similarity_threshold=0.15,
                        percentage_connections=percentage_connections) 
        modularity, _, _ = get_network(cross_corr_filtered_modularity, parties, party_clrs=config['party_clrs'])
        modularity_list.append({
            "time": str(ym),
            "modularity": modularity
        })
    
        # ----------------- L1 DISTANCE ON NON-THRESHOLDED NETWORK -----------------
        # still apply `prune_connections` to mask the upper triangle
        cross_corr_all = prune_correlations(
                cross_corr, method='similarity_threshold', 
                similarity_threshold=0,
                percentage_connections=percentage_connections) 
        # sum of weight changes normalized by the sum of weights at t and t-1
        _, _, edges = get_network(cross_corr_all, parties, party_clrs=config['party_clrs'])

        # reorganise the edges list - keep only BETWEEN-PARTY CONNECTIONS FOR THIS!
        edges_new = {f"{e['source'], e['target']}": e['weight'] for e in edges if parties.loc[e['source']]!=parties.loc[e['target']]}
        turnover = get_edge_turnover(edges_new, edges_prev) if idx>0 else 0
        
        edge_weighted_turnover_list.append({
                "time": str(ym),
                "edge_turnover": turnover
            })
        
        edges_prev = edges_new

        # ----------------- MEAN MP CORRELATIONS W/PARTIES -----------------
        parties_for_iteration = np.setdiff1d(parties.values.unique().dropna(), ['Neatkarīgs'])
        for MP in cross_corr_all.index:
            party_corrs = {}
            for party in  parties_for_iteration:
                party_mps = parties[parties==party].index
                vals = cross_corr_all.loc[MP, party_mps]
                if np.isnan(vals).all(): # happens for MPs not in parliament
                    mean_corr = np.nan
                else:
                    mean_corr = np.nanmean(cross_corr_all.loc[MP, party_mps])
                party_corrs[party] = mean_corr
            
            corr_sum = np.nansum(list(party_corrs.values()))
            for party in  parties_for_iteration:
                mp_party_corr_list[MP][party].append({
                        "time": str(ym),
                        "corr": float(party_corrs[party]/corr_sum) if not pd.isna(party_corrs[party]) else None,
                        "clr": config['party_clrs'][party]
                    })
                
        # ----------------- WITHIN-COALITION COHESION -----------------
        for coalition, tlt, clr in zip([coalition1, coalition2], 
                                       ["Kariņa 2. koalīcija", "Siliņas koalīcija"],
                                       ["#33a4a2", "#6f6dca"]):
            party_mps = parties[parties.isin(coalition)].index
            vals = cross_corr_all.loc[party_mps, party_mps].to_numpy()
            bottom_triangle = vals[np.tril_indices_from(vals, k=-1)] # should already be the case for cross_corr_all, but just in case
            coalition_mean = np.nanmean(bottom_triangle)
            coalition_cohesion_list[tlt].append({
                        "time": str(ym),
                        "corr": coalition_mean, 
                        "clr": clr
                    })


    with open(ROOT/"data/modularity.json", "w", encoding="utf-8") as f:
        json.dump(modularity_list, f, indent=2)
    with open(ROOT/"data/networks.json", "w", encoding="utf-8" ) as f:
        json.dump(networks_dict, f, indent=2, ensure_ascii=False)
    with open(ROOT/"data/edge_turnover.json", "w", encoding="utf-8") as f:
        json.dump(edge_weighted_turnover_list, f, indent=2)
    with open(ROOT/"data/MP_correlations.json", "w", encoding="utf-8") as f:
        json.dump(mp_party_corr_list, f, indent=2, ensure_ascii=False)
    with open(ROOT/"data/coalition_cohesion.json", "w", encoding="utf-8") as f:
        json.dump(coalition_cohesion_list, f, indent=2, ensure_ascii=False)


def get_network(cross_corr, parties, party_clrs):
    # LEIDEN CLUSTERING ALGORITHM: identifies groups of nodes that are more densely connected to each other
    # than to therest of the network, prioritising MODULARITY so that the clusters are well-defined and meaningful.

    # Modularity = do nodes WITHIN a community are more connected than expected by chance? value between -1 and 1

    # LEIDEN VS. LOUVAIN
    # ---------- Leiden makes sure that every cluster is connected; Louvain can sometimes create disconnected clusters
    # ---------- Leiden converges faster
    # ---------- Leiden allows granularity customisation
            
    # The Leiden algorithm:
    # 1. Nodes are assigned to individual clusters. Then they get moved between communities to maximise modularity.
    # 2. Communities are refined to ensure proper internal connections
    # 3. Communities are aggregated into super-nodes to simplify network structure
    # REPEAT

    graph = nx.Graph()

    # EDGES
    # `edges` should be a list of tuples defining which node is connected to which
    edges, name_to_idx, idx_to_name = get_edges(cross_corr)

    graph.add_weighted_edges_from(edges)  

    # compute modularity
    communities = list(greedy_modularity_communities(graph))
    mod_score = modularity(graph, communities)

    # extract graph info
    pos = nx.spring_layout(graph, seed=42)
    nodes = []
    for node in graph.nodes():
        nodes.append({
            "id": idx_to_name[int(str(node))],
            "party": parties.loc[idx_to_name[int(str(node))]],
            "clr": party_clrs[parties.loc[idx_to_name[int(str(node))]]], 
            "x": float(pos[node][0]),
            "y": float(pos[node][1])
        })

    edges_json = []
    for u, v in graph.edges():
        edges_json.append({
            "source": idx_to_name[int(str(u))],
            "target": idx_to_name[int(str(v))],
            "weight": graph[u][v]["weight"]
        })
    network_info = {
            "nodes": nodes,
            "edges": edges_json
        }
    
    return mod_score, network_info, edges_json

    # fig, ax= plt.subplots(1,1,figsize=(8, 8))
    # pos = nx.spring_layout(graph, seed=42)      # use a seed for consistent layout

    # # Draw the graph with additional details
    # nx.draw(
    #     graph, pos, with_labels=True, node_color=node_clrs,
    #     node_size=500, font_size=10, font_color='black', edge_color='gray'
    # )
    # fig.savefig(ROOT/"data/network.png", dpi=300)

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent

    parser = argparse.ArgumentParser()
    parser.add_argument("--method", type=str, default='percentage_connections')
    parser.add_argument("--similarity_threshold", type=float, default=0.7)
    parser.add_argument("--percentage_connections", type=float, default=0.05)
    args = parser.parse_args()

    process_networks(ROOT, method=args.method,
                similarity_threshold=args.similarity_threshold, 
                percentage_connections=args.percentage_connections)
    
    # run like 
    # python get_networks.py --method similarity_threshold --similarity_threshold 0.3