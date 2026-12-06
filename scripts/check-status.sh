#!/bin/bash
# Quick diagnostic script for EC2 instance

echo "🔍 Checking DocMind AI Status..."
echo ""

echo "1. Testing EC2 connectivity..."
ping -c 2 3.26.155.209 2>/dev/null
if [ $? -eq 0 ]; then
    echo "✅ EC2 instance is reachable"
else
    echo "❌ EC2 instance is NOT reachable - Instance might be stopped"
    exit 1
fi

echo ""
echo "2. Testing Frontend (port 3000)..."
timeout 3 bash -c "curl -s http://3.26.155.209:3000" > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "✅ Frontend is responding"
else
    echo "❌ Frontend is NOT responding"
fi

echo ""
echo "3. Testing Backend (port 8080)..."
timeout 3 bash -c "curl -s http://3.26.155.209:8080" > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "✅ Backend is responding"
else
    echo "❌ Backend is NOT responding"
fi

echo ""
echo "4. If EC2 is reachable but ports aren't, SSH in and run:"
echo "   ssh -i docmind-key.pem ubuntu@3.26.155.209"
echo "   docker ps"
echo "   docker restart docmind-backend docmind-frontend"
