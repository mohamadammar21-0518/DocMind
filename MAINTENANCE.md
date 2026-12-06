# DocMind - Maintenance & Operations Guide

> Current EC2 deployment and configuration are in [CICD_SETUP.md](CICD_SETUP.md). The legacy direct-port commands below predate the HTTPS Compose deployment.

## 📋 Table of Contents
- [Database Management](#database-management)
- [CI/CD Pipeline](#cicd-pipeline)
- [Maintenance Tasks](#maintenance-tasks)
- [Monitoring & Logs](#monitoring--logs)
- [Backup & Recovery](#backup--recovery)
- [Cost Management](#cost-management)

---

## 🗄️ Database Management

### Current Setup
Your app uses **SQLite** for session storage on the EC2 instance:
- Location: `/app/sessions.db` (inside Docker container)
- Stores: User sessions, chat history, PDF metadata
- ChromaDB: Stores vector embeddings at `/data/chroma_db`

### Database on EC2

**View current database:**
```bash
# SSH into EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# Access backend container
docker exec -it docmind-backend bash

# Check database file
ls -lh /app/sessions.db

# View database content (install sqlite3 if needed)
apt-get update && apt-get install -y sqlite3
sqlite3 /app/sessions.db "SELECT * FROM sessions;"
```

### Persistent Data with Docker Volumes

**Current data locations:**
```bash
# Backend data volume (ChromaDB + SQLite)
docker volume inspect backend-data

# To backup the volume
docker run --rm -v backend-data:/data -v $(pwd):/backup ubuntu tar czf /backup/backend-data-backup.tar.gz /data
```

### Upgrade to PostgreSQL (Recommended for Production)

**Why upgrade?**
- Better concurrent access handling
- ACID compliance for multi-user scenarios
- Easier to scale and backup
- Better query performance

**Option 1: AWS RDS PostgreSQL (Recommended)**

1. **Create RDS Instance:**
```bash
aws rds create-db-instance \
    --db-instance-identifier docmind-postgres \
    --db-instance-class db.t3.micro \
    --engine postgres \
    --master-username docmind \
    --master-user-password YourSecurePassword123! \
    --allocated-storage 20 \
    --vpc-security-group-ids sg-your-security-group \
    --publicly-accessible \
    --region ap-southeast-2
```

2. **Update backend/.env:**
```bash
DATABASE_URL=postgresql://docmind:YourSecurePassword123!@docmind-postgres.xxxxx.ap-southeast-2.rds.amazonaws.com:5432/docmind
```

3. **Restart backend container:**
```bash
docker restart docmind-backend
```

**Option 2: PostgreSQL in Docker (Simple)**

1. **Create docker-compose.yml on EC2:**
```yaml
version: '3.8'

services:
  postgres:
    image: postgres:15-alpine
    container_name: docmind-postgres
    environment:
      POSTGRES_USER: docmind
      POSTGRES_PASSWORD: secure_password_here
      POSTGRES_DB: docmind
    volumes:
      - postgres-data:/var/lib/postgresql/data
    ports:
      - "5432:5432"
    restart: unless-stopped

  backend:
    image: docmind-backend:latest
    container_name: docmind-backend
    environment:
      DATABASE_URL: postgresql://docmind:secure_password_here@postgres:5432/docmind
      GROQ_API_KEY: ${GROQ_API_KEY}
      ADMIN_API_KEY: ${ADMIN_API_KEY}
      CHROMA_PERSIST_DIR: /data/chroma_db
    volumes:
      - backend-data:/data
    ports:
      - "8080:8080"
    depends_on:
      - postgres
    restart: unless-stopped

volumes:
  postgres-data:
  backend-data:
```

2. **Deploy with docker-compose:**
```bash
docker-compose up -d
```

**Cost comparison:**
- SQLite (current): $0 (included in EC2)
- PostgreSQL in Docker: $0 (uses EC2 storage)
- AWS RDS t3.micro: ~$15/month (separate from EC2)

---

## 🔄 CI/CD Pipeline

### Option 1: GitHub Actions (Recommended - Free)

Create `.github/workflows/deploy.yml`:

```yaml
name: Deploy to AWS EC2

on:
  push:
    branches: [ main ]
  workflow_dispatch:

jobs:
  deploy:
    runs-on: ubuntu-latest
    
    steps:
      - name: Checkout code
        uses: actions/checkout@v3

      - name: Deploy to EC2
        env:
          PRIVATE_KEY: ${{ secrets.EC2_SSH_KEY }}
          HOST: ${{ secrets.EC2_HOST }}
          USER: ubuntu
        run: |
          # Setup SSH
          echo "$PRIVATE_KEY" > private_key.pem
          chmod 600 private_key.pem
          
          # Deploy script
          ssh -o StrictHostKeyChecking=no -i private_key.pem ${USER}@${HOST} << 'ENDSSH'
            cd /home/ubuntu/DocMind-AI
            
            # Pull latest code
            git pull origin main
            
            # Rebuild and restart backend
            docker build -t docmind-backend:latest ./backend
            docker stop docmind-backend
            docker rm docmind-backend
            docker run -d \
              --name docmind-backend \
              --restart unless-stopped \
              -p 8080:8080 \
              -e GROQ_API_KEY="${GROQ_API_KEY}" \
              -e ADMIN_API_KEY="${ADMIN_API_KEY}" \
              -e CHROMA_PERSIST_DIR=/data/chroma_db \
              -v backend-data:/data \
              docmind-backend:latest
            
            # Rebuild and restart frontend
            docker build -t docmind-frontend:latest ./frontend
            docker stop docmind-frontend
            docker rm docmind-frontend
            docker run -d \
              --name docmind-frontend \
              --restart unless-stopped \
              -p 3000:3000 \
              docmind-frontend:latest
            
            # Cleanup old images
            docker image prune -f
          ENDSSH
```

**Setup GitHub Secrets:**
1. Go to: https://github.com/mohamadammar21-0518/DocMind-AI/settings/secrets/actions
2. Add secrets:
   - `EC2_SSH_KEY`: Content of your `docmind-key.pem` file
   - `EC2_HOST`: `3.26.155.209`
   - `GROQ_API_KEY`: Your Groq API key
   - `ADMIN_API_KEY`: Your admin API key

**How it works:**
- Push to `main` → Automatically deploys to EC2
- Zero downtime: Builds new images before stopping old containers
- Automatic cleanup of unused Docker images

### Option 2: Simple Deploy Script (Manual Trigger)

Create `scripts/deploy.sh`:

```bash
#!/bin/bash
set -e

echo "🚀 Deploying DocMind to EC2..."

# Variables
EC2_HOST="3.26.155.209"
EC2_USER="ubuntu"
KEY_FILE="docmind-key.pem"

# SSH and deploy
ssh -i "$KEY_FILE" "$EC2_USER@$EC2_HOST" << 'ENDSSH'
  cd /home/ubuntu/DocMind-AI
  
  echo "📦 Pulling latest code..."
  git pull origin main
  
  echo "🔨 Building backend..."
  docker build -t docmind-backend:latest ./backend
  
  echo "🔄 Restarting backend..."
  docker stop docmind-backend || true
  docker rm docmind-backend || true
  docker run -d \
    --name docmind-backend \
    --restart unless-stopped \
    -p 8080:8080 \
    -e GROQ_API_KEY="your_groq_api_key_here" \
    -e ADMIN_API_KEY="admin_Secure123321" \
    -e CHROMA_PERSIST_DIR=/data/chroma_db \
    -v backend-data:/data \
    docmind-backend:latest
  
  echo "🔨 Building frontend..."
  docker build -t docmind-frontend:latest ./frontend
  
  echo "🔄 Restarting frontend..."
  docker stop docmind-frontend || true
  docker rm docmind-frontend || true
  docker run -d \
    --name docmind-frontend \
    --restart unless-stopped \
    -p 3000:3000 \
    docmind-frontend:latest
  
  echo "🧹 Cleaning up..."
  docker image prune -f
  
  echo "✅ Deployment complete!"
ENDSSH

echo "🎉 DocMind successfully deployed!"
```

**Usage:**
```bash
chmod +x scripts/deploy.sh
./scripts/deploy.sh
```

---

## 🛠️ Maintenance Tasks

### Daily Tasks (Automated)

**1. Health Check Script**

Create `scripts/health-check.sh` on EC2:

```bash
#!/bin/bash

# Check if containers are running
BACKEND_STATUS=$(docker inspect -f '{{.State.Running}}' docmind-backend 2>/dev/null || echo "false")
FRONTEND_STATUS=$(docker inspect -f '{{.State.Running}}' docmind-frontend 2>/dev/null || echo "false")

echo "Backend: $BACKEND_STATUS"
echo "Frontend: $FRONTEND_STATUS"

# Check HTTP endpoints
BACKEND_HTTP=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8080/docs)
FRONTEND_HTTP=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:3000)

echo "Backend HTTP: $BACKEND_HTTP"
echo "Frontend HTTP: $FRONTEND_HTTP"

# Restart if down
if [ "$BACKEND_STATUS" = "false" ]; then
    echo "Backend is down! Restarting..."
    docker start docmind-backend
fi

if [ "$FRONTEND_STATUS" = "false" ]; then
    echo "Frontend is down! Restarting..."
    docker start docmind-frontend
fi
```

**Add to crontab (runs every 5 minutes):**
```bash
crontab -e
# Add this line:
*/5 * * * * /home/ubuntu/health-check.sh >> /home/ubuntu/health-check.log 2>&1
```

### Weekly Tasks

**1. Database Cleanup (Remove old sessions > 30 days)**

Add endpoint to `backend/main.py`:

```python
@app.post("/admin/purge-old-sessions")
def purge_old_sessions(days: int = 30, api_key: str = Header(None, alias="X-Admin-Key")):
    """Delete sessions older than specified days."""
    if api_key != os.getenv("ADMIN_API_KEY"):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    
    deleted = session_store.purge_old(days=days)
    return {"deleted": deleted, "days": days}
```

**Run weekly via cron:**
```bash
# Every Sunday at 2 AM
0 2 * * 0 curl -X POST -H "X-Admin-Key: admin_Secure123321" http://localhost:8080/admin/purge-old-sessions?days=30
```

**2. Docker Cleanup**

```bash
# Remove unused images, containers, volumes
docker system prune -a --volumes -f

# Check disk usage
df -h
docker system df
```

**3. Backup (see Backup section below)**

### Monthly Tasks

**1. Update Dependencies**

```bash
# Backend
cd backend
pip list --outdated
pip install --upgrade -r requirements.txt

# Frontend
cd frontend
npm outdated
npm update
```

**2. Security Updates**

```bash
# Update Ubuntu packages
sudo apt update && sudo apt upgrade -y

# Check for Docker updates
docker version
```

**3. Review Logs & Metrics**

```bash
# Check container logs
docker logs docmind-backend --tail 100
docker logs docmind-frontend --tail 100

# Check disk usage
df -h

# Check memory
free -h
```

---

## 📊 Monitoring & Logs

### View Logs

**Real-time logs:**
```bash
# Backend logs
docker logs -f docmind-backend

# Frontend logs
docker logs -f docmind-frontend

# Last 100 lines
docker logs --tail 100 docmind-backend
```

**Export logs:**
```bash
# Save last 1000 lines to file
docker logs --tail 1000 docmind-backend > backend-logs-$(date +%Y%m%d).log
```

### Container Stats

```bash
# Real-time container resource usage
docker stats

# Check specific container
docker stats docmind-backend docmind-frontend
```

### Application Metrics

**Query logs endpoint:**
```bash
curl -H "X-Admin-Key: admin_Secure123321" http://3.26.155.209:8080/admin/query-logs
```

### AWS CloudWatch (Optional)

Install CloudWatch agent for metrics:

```bash
# Install CloudWatch agent
wget https://s3.amazonaws.com/amazoncloudwatch-agent/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb
sudo dpkg -i amazon-cloudwatch-agent.deb

# Configure monitoring
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-config-wizard
```

Monitors: CPU, Memory, Disk, Network

---

## 💾 Backup & Recovery

### Manual Backup

**1. Backup Database & ChromaDB:**

```bash
# On EC2
docker exec docmind-backend tar czf /tmp/backend-backup.tar.gz /app/sessions.db /data/chroma_db

# Copy to local machine
docker cp docmind-backend:/tmp/backend-backup.tar.gz ./backup-$(date +%Y%m%d).tar.gz

# Download to your computer (run from local terminal)
scp -i docmind-key.pem ubuntu@3.26.155.209:/home/ubuntu/backup-*.tar.gz ./
```

**2. Backup Docker Volumes:**

```bash
# Backup backend-data volume
docker run --rm \
  -v backend-data:/data \
  -v /home/ubuntu/backups:/backup \
  ubuntu tar czf /backup/backend-data-$(date +%Y%m%d).tar.gz /data
```

### Automated Backup Script

Create `scripts/backup.sh` on EC2:

```bash
#!/bin/bash
BACKUP_DIR="/home/ubuntu/backups"
DATE=$(date +%Y%m%d-%H%M%S)

mkdir -p $BACKUP_DIR

echo "Starting backup at $DATE"

# Backup backend data volume
docker run --rm \
  -v backend-data:/data \
  -v $BACKUP_DIR:/backup \
  ubuntu tar czf /backup/backend-$DATE.tar.gz /data

# Keep only last 7 days of backups
find $BACKUP_DIR -name "backend-*.tar.gz" -mtime +7 -delete

echo "Backup completed: $BACKUP_DIR/backend-$DATE.tar.gz"
```

**Add to crontab (daily at 3 AM):**
```bash
0 3 * * * /home/ubuntu/scripts/backup.sh >> /home/ubuntu/backup.log 2>&1
```

### Restore from Backup

```bash
# Stop backend container
docker stop docmind-backend

# Restore volume
docker run --rm \
  -v backend-data:/data \
  -v /home/ubuntu/backups:/backup \
  ubuntu tar xzf /backup/backend-20261206.tar.gz -C /

# Start backend
docker start docmind-backend
```

### Upload Backups to S3 (Recommended)

```bash
# Install AWS CLI (already installed)
# Create S3 bucket
aws s3 mb s3://docmind-backups-20261206 --region ap-southeast-2

# Upload backup
aws s3 cp /home/ubuntu/backups/backend-20261206.tar.gz s3://docmind-backups-20261206/

# Add to backup script
aws s3 sync /home/ubuntu/backups/ s3://docmind-backups-20261206/ --delete
```

---

## 💰 Cost Management

### Current Monthly Costs

| Service | Type | Cost/Month |
|---------|------|------------|
| EC2 t3.medium | 4GB RAM, 2 vCPU | ~$30 |
| EBS Storage | 40GB | ~$4 |
| Data Transfer | First 100GB free | $0-5 |
| **Total** | | **~$34-39/month** |

**Budget remaining:** $100 - $39 = **$61** (~1.5 more months)

### Cost Optimization

**Option 1: Downgrade to t3.small (Enough for demo)**
```bash
# Stop instance
aws ec2 stop-instances --instance-ids i-your-instance-id

# Change instance type (via AWS Console is easier)
# Saves: ~$15/month
```

**Option 2: Use Spot Instances (70% cheaper)**
- Risk: Can be terminated anytime
- Good for: Development/testing
- Not recommended for: Production demo

**Option 3: Schedule Start/Stop**

Create `scripts/schedule-ec2.sh`:

```bash
# Stop instance at night (11 PM)
0 23 * * * aws ec2 stop-instances --instance-ids i-your-instance-id

# Start in morning (8 AM)
0 8 * * * aws ec2 start-instances --instance-ids i-your-instance-id
```

**Saves:** ~40% by running only 9 hours/day

### Monitor Spending

```bash
# Check current month costs
aws ce get-cost-and-usage \
  --time-period Start=2026-12-01,End=2026-12-31 \
  --granularity MONTHLY \
  --metrics BlendedCost

# Set billing alarm (via AWS Console)
# CloudWatch → Alarms → Create Alarm → Billing
```

---

## 🚨 Troubleshooting

### Container Won't Start

```bash
# Check logs
docker logs docmind-backend

# Check container status
docker ps -a

# Restart container
docker restart docmind-backend

# Rebuild if needed
cd /home/ubuntu/DocMind-AI/backend
docker build -t docmind-backend:latest .
docker stop docmind-backend && docker rm docmind-backend
# Run docker run command again
```

### Out of Disk Space

```bash
# Check disk usage
df -h

# Clean Docker
docker system prune -a --volumes -f

# Check large files
du -sh /* | sort -h

# Expand EBS volume (see README)
```

### Database Locked (SQLite)

**Cause:** Multiple processes accessing SQLite
**Fix:** Upgrade to PostgreSQL (see Database section)

### High Memory Usage

```bash
# Check memory
free -h

# Check processes
docker stats

# Restart containers
docker restart docmind-backend docmind-frontend
```

---

## 📚 Quick Reference

### Essential Commands

```bash
# SSH to EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# View running containers
docker ps

# View logs
docker logs -f docmind-backend

# Restart services
docker restart docmind-backend docmind-frontend

# Check disk space
df -h

# Check memory
free -h

# View backups
ls -lh /home/ubuntu/backups/

# Deploy new version
cd /home/ubuntu/DocMind-AI && git pull && docker-compose up -d --build
```

### Important Files on EC2

```
/home/ubuntu/
├── DocMind-AI/              # Git repository
├── docmind-key.pem          # SSH private key
├── backups/                 # Backup directory
├── scripts/                 # Maintenance scripts
│   ├── backup.sh
│   ├── health-check.sh
│   └── deploy.sh
└── logs/                    # Log files
```

### Support Resources

- **GitHub Issues:** https://github.com/mohamadammar21-0518/DocMind-AI/issues
- **AWS Documentation:** https://docs.aws.amazon.com/ec2/
- **Docker Docs:** https://docs.docker.com/
- **FastAPI Docs:** https://fastapi.tiangolo.com/

---

## ✅ Maintenance Checklist

### Weekly
- [ ] Check application health (frontend/backend up)
- [ ] Review error logs
- [ ] Run database cleanup (delete old sessions)
- [ ] Check disk space (should be < 70% full)
- [ ] Verify backups exist

### Monthly
- [ ] Update dependencies (pip, npm)
- [ ] Security updates (Ubuntu packages)
- [ ] Review AWS billing
- [ ] Test restore from backup
- [ ] Review and rotate logs

### Quarterly
- [ ] Review and optimize database
- [ ] Update documentation
- [ ] Security audit
- [ ] Disaster recovery test

---

**Last Updated:** December 6, 2026  
**Maintainer:** mohamadammar21-0518
