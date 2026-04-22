#!/bin/bash
# Product Mix Database - Web Application Startup Script

echo "=========================================="
echo "Product Mix Database Web Application"
echo "=========================================="
echo ""

# Check if Python is installed
if ! command -v python &> /dev/null; then
    echo "Error: Python is not installed or not in PATH"
    exit 1
fi

# Check if Flask is installed
echo "[*] Checking dependencies..."
python -c "import flask" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "[!] Flask not installed. Installing dependencies..."
    pip install flask pandas openpyxl
fi

# Navigate to web app directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WEB_DIR="$SCRIPT_DIR/product_mix_web"

if [ ! -d "$WEB_DIR" ]; then
    echo "Error: Web directory not found at $WEB_DIR"
    exit 1
fi

echo "[+] Starting Product Mix Database Web Application..."
echo "[+] Navigate to: http://localhost:5000"
echo ""
echo "Press Ctrl+C to stop the server"
echo ""

# Run the Flask app
cd "$WEB_DIR"
python app.py
