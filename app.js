let modularityData;
let networksData;
let turnoverData;
let mpData;
let cohesionData;
let eventsData;
let cy;

async function init() {

    modularityData =
        await fetch("data/modularity.json")
        .then(r => r.json());

    networksData =
        await fetch("data/networks.json")
        .then(r => r.json());
    
    // turnoverData =
    //     await fetch("data/edge_turnover.json")
    //     .then(r => r.json());
    
    eventsData = 
        await fetch("data/notable_events.json")
        .then(r => r.json())
    
    mpData = 
        await fetch("data/MP_correlations.json",{
                cache: "no-store"
            })
        .then(r => r.json())
    
    cohesionData = 
        await fetch("data/coalition_cohesion.json",{
                cache: "no-store"
            })
        .then(r => r.json())

    makeLinePlot("lineplot1", modularityData, "modularity", "Modularitāte", "Modularitāte", "Modularitāte");

    // makeLinePlot("lineplot2", turnoverData, "edge_turnover", "Šķautņu izmaiņas", "Šķautņu izmaiņas");
    
    makeMultiLinePlot("cohesionplot", cohesionData, "Koalīciju saliedētība valdīšanas laikā un ārpus tā", 
                    true, 8, 3, true)

    // initialize the network plot with the first month
    const firstMonth = modularityData[0].time;
    updateNetwork(firstMonth);

    const defaultMP = Object.keys(mpData)[13];
    makeMultiLinePlot("mpplot", mpData[defaultMP], defaultMP, false, 4, 2)

}

init();

function makeLinePlot(lineplot_id, data, yField, hoverLabel, title) {

    const trace = {
        x: data.map(d => d.time),
        y: data.map(d => d[yField]),
        mode: "lines+markers",
        type: "scatter",
        line: {
                color: "#b0c1c2",   // line colour
                width: 3
                    },
        marker: {
                color: "#b0c1c2",   // marker facecolour
                size: 8,
                line: { // marker edgecolour
                        color: "black",
                        width: 1
                    }
            },

        customdata: data.map(d =>
                    new Date(d.time + "-01")
                ),

         hovertemplate:
                "%{customdata|%b %Y}<br>" +
                `${hoverLabel}: %{y:.2f}<extra></extra>`
    };

    const layout = {
            title: {
                text: title
                },
            clickmode: "event+select",
            xaxis: {
                    type: "category"
                },
            yaxis: {
                    title: title
                },
            shapes: eventsData.map(e => ({
                        type: "line",

                        x0: e.date,
                        x1: e.date,

                        y0: 0,
                        y1: 1,

                        yref: "paper",

                        line: {
                            color: "grey",
                            width: 2,
                            dash: "dot"
                        }
                    })),
            annotations: eventsData.map(e => ({
                    x: e.date,
                    xshift: 6,
                    y: 0.1,
                    yref: "paper", // interpret y val wrt figure, not actual y vals
                    text: e.label,
                    showarrow: false,
                    textangle: -90,
                    font: {
                        size: 12
                    },
                    yanchor: "bottom",
                }))
        };

    Plotly.newPlot(
        lineplot_id,
        [trace],
        layout
    ).then(function (plot) {
        plot.on("plotly_click", function (data) {
            const month = data.points[0].x;
            console.log("CLICKED:", month);
            updateNetwork(month);
        });
    });


    document.getElementById(lineplot_id).addEventListener("click", () => {
        console.log("DOM CLICK (not Plotly)");
    });
}

function makeMultiLinePlot(lineplot_id, data, title, showlegend_bool=false,
                        markersize=4, linewidth=2, clickable_bool=false
) {
    const traces = [];
    Object.entries(data).forEach(([party, values]) => {
        const partyLabelMap = {"Nacionāļi": "NA"};
        const displayLabel = partyLabelMap[party] ?? party;

        traces.push({
            x: values.map(v => v.time),
            y: values.map(v => v.corr),
            mode: "lines+markers",
            type: "scatter",
            name: party,
            connectgaps: true, // interpolates
            line: {
                color: values[0].clr,   // line colour
                width: linewidth
                    },
            marker: {
                    color: values[0].clr,   // marker facecolour
                    size: markersize,

                    },
            customdata: values.map(v =>
                new Date(v.time + "-01")
            ),
            hovertemplate:
                "%{customdata|%b %Y}<br>" +
                `${displayLabel}: %{y:.2f}<extra></extra>`
        });
    });

    const layout = {
        title: {
            text: title
        },
        xaxis: {
            type: "category"
        },
        yaxis: {
            title: "Vidējā deputātu balsojumu korelācija"
        },
        hovermode: "closest",
        showlegend: showlegend_bool,
    
         legend: {
                orientation: "h",      // legend layout: h=single row
                x: 0.5,                // centre horizontally
                xanchor: "center",
                y: 1.05,               
                yanchor: "bottom"
            },

        shapes: eventsData.map(e => ({
            type: "line",
            x0: e.date,
            x1: e.date,

            y0: 0,
            y1: 1,
            yref: "paper",
            line: {
                color: "grey",
                width: 2,
                dash: "dot"
            }
        })),

        annotations: eventsData.map(e => ({
            x: e.date,
            xshift: 6,
            y: 0.1,
            yref: "paper",

            text: e.label,
            showarrow: false,
            textangle: -90,
            font: {
                size: 12
            },
            yanchor: "bottom"
        }))
    };

    Plotly.react(lineplot_id, traces, layout).then(function (plot) {
            if (clickable_bool) {
                plot.on("plotly_click", function (data) {
                    const month = data.points[0].x;
                    console.log("CLICKED:", month);
                    updateNetwork(month);
                });
            }

        });
}

// helper functions to highlight nodes that are clicked on
// and restore the starting view upon a double-click
function showAll() {
    cy.elements().show();
    cy.elements().style('opacity', 1);
}
function fadeNonNeighborhood(node) {
    const neighborhood = node.closedNeighborhood();

    cy.elements().forEach(el => {
        if (neighborhood.contains(el)) {
            el.style('opacity', 1);
        } else {
            el.style('opacity', 0.1);
        }
    });
}
function focusNode(node) {
    const neighborhood = node.closedNeighborhood();

    cy.elements().forEach(el => {
        if (neighborhood.contains(el)) {
            el.style('opacity', 1);
        } else {
            el.style('opacity', 0.1);
        }
    });
}

// legend
function buildLegend(net) {
    const legend = document.getElementById("legend");
    legend.innerHTML = "";

    const parties = {};

    net.nodes.forEach(n => {
        parties[n.party] = n.clr;
    });

    Object.entries(parties).forEach(([party, color]) => {
        // rename NA
        const partyLabelMap = {"Nacionāļi": "NA"};
        const displayLabel = partyLabelMap[party] ?? party;

        const item = document.createElement("div");

        item.style.display = "flex";
        item.style.alignItems = "center";

        item.innerHTML = `
            <div style="
                width:12px;
                height:12px;
                background:${color};
                margin-right:8px;
                border:1px solid #000;
            "></div>
            <span>${displayLabel}</span>
        `;

        legend.appendChild(item);
    });
}


function updateNetwork(month) {
    document.getElementById("network-date").textContent =
        `${month}`;

    const net = networksData[month];
    const elements = [];

    // nodes
    net.nodes.forEach(n => {
        elements.push({
            data: {
                id: n.id,
                label: n.id,
                color: n.clr
            },

            position: {
                x: n.x * 700,
                y: n.y * 700
            }
        });
    });

    // edges
    net.edges.forEach(e => {
        elements.push({
            data: {
                source: e.source,
                target: e.target,
                weight: e.weight
            }
        });
    });

    // destroy old graph if exists
    if (cy) {
        cy.destroy();
    }

    cy = cytoscape({
        container: document.getElementById("network"),
        elements: elements,
        style: [
            {
                selector: "node",
                style: {
                    "background-color": "data(color)",
                    "font-size": 30,
                    "border-width": 2,
                    "border-color": "#333",
                    "z-index": 10
                }
            },

            {
                selector: "edge",
                style: {
                    "width": "mapData(weight, 0.3, 1, 0.3, 4)",
                    "line-color": "#7b7676",
                    "opacity": "mapData(weight, 0.3, 1, 0.05, 1)"
                }
            }
        ],

        layout: {
            name: "preset"
        }
    });

    // add hover label
    cy.on('mouseover', 'node', function(evt) {
            const node = evt.target;
            node.style('label', node.data('label'));
        });
    
    cy.on('mouseout', 'node', function(evt) {
        const node = evt.target;
        node.style('label', '');
        });
    
    // add node higlighting upon click
    cy.on('tap', 'node', function(evt) {
            focusNode(evt.target);
        });

    let lastTapTime = 0;

    cy.on('tap', function(evt) {
        const now = Date.now();

        // background double click
        if (evt.target === cy) {
            if (now - lastTapTime < 300) {
                showAll();

                cy.layout({
                    name: 'preset',   // or your original layout
                    animate: true
                }).run();
            }
            lastTapTime = now;
        }
    });

    // MP selector
    cy.on("tap", "node", function(evt) {
    const mp = evt.target.id();
    makeMultiLinePlot(
                "mpplot",
                mpData[mp],
                mp
            );
        });


     // legend
    buildLegend(net);
}