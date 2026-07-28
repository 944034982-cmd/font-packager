cd "$(dirname "$0")"
printf '\n' | /opt/anaconda3/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 8504 --server.headless true --browser.gatherUsageStats false
