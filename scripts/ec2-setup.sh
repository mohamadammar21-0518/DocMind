#!/bin/bash

# ec2-setup.sh - Initial setup script for EC2 instance
# Run this ONCE on a fresh EC2 instance after connecting via SSH

set -e

echo "🚀 Setting up DocMind AI on EC2..."

# Update system
echo "📦 Updating system packages..."
sudo apt update && sudo apt upgrade -y

# Install Docker
echo "🐳 Installing Docker..."
sudo apt install -y docker.io
sudo systemctl start docker
sudo systemctl enable docker
sudo usermod -aG docker ubuntu

# Install Git
echo "📚 Installing Git..."
sudo apt install -y git

# Install AWS CLI (if not already installed)
echo "☁️ Installing AWS CLI..."
if ! command -v aws &> /dev/null; then
    curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
    sudo apt install -y unzip
    unzip awscliv2.zip
    sudo ./aws/install
    rm -rf aws awscliv2.zip
else
    echo "AWS CLI already installed"
fi

# Clone repository
echo "📥 Cloning DocMind AI repository..."
cd /home/ubuntu
if [ ! -d "DocMind-AI" ]; then
    git clone https://github.com/mohamadammar21-0518/DocMind-AI.git
else
    echo "Repository already exists, pulling latest..."
    cd DocMind-AI
    git pull origin main
    cd ..
fi

# Create directories
echo "📁 Creating necessary directories..."
mkdir -p /home/ubuntu/backups
mkdir -p /home/ubuntu/scripts
mkdir -p /home/ubuntu/logs

# Copy maintenance scripts to home directory
echo "📝 Setting up maintenance scripts..."
cp /home/ubuntu/DocMind-AI/scripts/health-check.sh /home/ubuntu/scripts/
cp /home/ubuntu/DocMind-AI/scripts/backup.sh /home/ubuntu/scripts/
chmod +x /home/ubuntu/scripts/*.sh

# Build Docker images
echo "🔨 Building Docker images..."
cd /home/ubuntu/DocMind-AI

echo "Building backend..."
docker build -t docmind-backend:latest ./backend

echo "Building frontend..."
docker build -t docmind-frontend:latest ./frontend

# Start containers
echo "🚀 Starting containers..."

# Backend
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

# Frontend
docker run -d \
  --name docmind-frontend \
  --restart unless-stopped \
  -p 3000:3000 \
  docmind-frontend:latest

echo "⏳ Waiting for services to start..."
sleep 15

# Setup cron jobs
echo "⏰ Setting up automated tasks..."

# Health check every 5 minutes
(crontab -l 2>/dev/null; echo "*/5 * * * * /home/ubuntu/scripts/health-check.sh") | crontab -

# Backup daily at 3 AM
(crontab -l 2>/dev/null; echo "0 3 * * * /home/ubuntu/scripts/backup.sh") | crontab -

# Database cleanup weekly on Sunday at 2 AM
(crontab -l 2>/dev/null; echo "0 2 * * 0 curl -s -X POST -H 'X-Admin-Key: admin_Secure123321' http://localhost:8080/admin/purge-old-sessions?days=30 >> /home/ubuntu/logs/cleanup.log") | crontab -

echo "✅ Setup completed!"
echo ""
echo "📊 Container Status:"
docker ps

echo ""
echo "🌐 Your application is now running:"
echo "   Frontend: http://$(curl -s ifconfig.me):3000"
echo "   Backend:  http://$(curl -s ifconfig.me):8080/docs"
echo ""
echo "⚠️  IMPORTANT: Update the GROQ_API_KEY in the backend container:"
echo "   docker stop docmind-backend"
echo "   docker rm docmind-backend"
echo "   # Then run docker run with your actual API key"
echo ""
echo "📝 Next steps:"
echo "   1. Configure your security group to allow ports 3000 and 8080"
echo "   2. Update the GROQ_API_KEY environment variable"
echo "   3. Test the application in your browser"
echo "   4. Set up GitHub Actions secrets for CI/CD"
echo ""
echo "📚 See MAINTENANCE.md for ongoing maintenance tasks"
