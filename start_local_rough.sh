#!/bin/bash
cd "$(dirname "$0")"
streamlit run app_rough.py --server.port 8898 --server.address 0.0.0.0 --server.headless true