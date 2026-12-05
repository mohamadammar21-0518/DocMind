#!/bin/bash

# deploy-local.sh - Manual deployment script from your local machine
# Usage: ./scripts/deploy-local.sh

set -e

echo "🚀 Deploying DocMind AI to AWS EC2..."

# Variables
EC2_HOST="3.26.155.209"
EC2_USER="ubuntu"
KEY_FILE="docmind-key.pem"

# Check if key file exists
if [ ! -f "$KEY_FILE" ]; then
    echo "❌ Error: SSH key file '$KEY_FILE' not found!"
    echo "Please place your EC2 private key in the project root."
    exit 1
fi

echo "📡 Connecting to EC2 instance: $EC2_HOST"

# SSH and deploy
ssh -i "$KEY_FILE" "$EC2_USER@$EC2_HOST" << 'ENDSSH'
  set -e
  
  cd /home/ubuntu/DocMind-AI
  
  echo "📦 Pulling latest code from GitHub..."
  git pull origin main
  
  echo "🔨 Building backend Docker image..."
  docker build -t docmind-backend:latest ./backend
  
  echo "🔄 Restarting backend container..."
  docker stop docmind-backend || true
  docker rm docmind-backend || true
  docker run -d \
    --name docmind-backend \
    --restart unless-stopped \
    -p 8080:8080 \
    -e GROQ_API_KEY="your_groq_api_key_here" \
    -e ADMIN_API_KEY="admin_Secure123321" \
    -e CHROMA_PERSIST_DIR=/data/chroma_db \
    -e USE_LOCAL_MODELS=true \
    -v backend-data:/data \
    docmind-backend:latest
  
  echo "⏳ Waiting for backend to start..."
  sleep 10
  
  echo "🔨 Building frontend Docker image..."
  docker build -t docmind-frontend:latest ./frontend
  
  echo "🔄 Restarting frontend container..."
  docker stop docmind-frontend || true
  docker rm docmind-frontend || true
  docker run -d \
    --name docmind-frontend \
    --restart unless-stopped \
    -p 3000:3000 \
    docmind-frontend:latest
  
  echo "⏳ Waiting for frontend to start..."
  sleep 10
  
  echo "🧹 Cleaning up old Docker images..."
  docker image prune -f
  
  echo "✅ Deployment complete!"
  echo ""
  echo "📊 Container Status:"
  docker ps --filter "name=docmind"
  
  echo ""
  echo "💾 Disk Usage:"
  df -h | grep -E "Filesystem|/dev/nvme0n1p1"
ENDSSH

echo ""
echo "🎉 DocMind AI successfully deployed!"
echo "📍 Frontend: http://$EC2_HOST:3000"
echo "📍 Backend API: http://$EC2_HOST:8080/docs"
echo "⏰ Deployed at: $(date)"
