# Demand Radar dashboard page

`index.html` is the page of the Demand Radar dashboard (a Claude "Data" artifact). It reads five datasets:
`ranking`, `popular`, `trend`, `collection` and `summary`, each a JSON file `{rows, meta}` produced by
`python3 -m analyze.dashboard_export` after the daily analysis. The page holds no data itself; the files
are uploaded to the dashboard, which stays private to its owner unless shared.
