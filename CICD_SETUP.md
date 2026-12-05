# CI/CD Setup Guide for DocMind AI

## 🎯 Overview

This guide will help you set up automated deployment (CI/CD) for your DocMind AI application using GitHub Actions. Every time you push code to the `main` branch, your application will automatically deploy to AWS EC2.

---

## 📋 Prerequisites

- ✅ GitHub repository: https://github.com/mohamadammar21-0518/DocMind-AI
- ✅ AWS EC2 instance running (3.26.155.209)
- ✅ Docker containers deployed and working
- ✅ SSH access to EC2 instance (`docmind-key.pem`)

---

## 🔐 Step 1: Configure GitHub Secrets

GitHub Secrets allow you to store sensitive information (API keys, SSH keys) securely.

### Navigate to GitHub Secrets

1. Go to: https://github.com/mohamadammar21-0518/DocMind-AI/settings/secrets/actions
2. Click **"New repository secret"** for each of the following:

### Required Secrets

| Secret Name | Value | Description |
|-------------|-------|-------------|
| `EC2_SSH_KEY` | Contents of `docmind-key.pem` file | Your EC2 private SSH key |
| `EC2_HOST` | `3.26.155.209` | Your EC2 public IP address |
| `GROQ_API_KEY` | `gsk_your_actual_groq_api_key_here` | Your Groq API key |
| `ADMIN_API_KEY` | `admin_Secure123321` | Your admin API key |

### How to Add Secrets

**For EC2_SSH_KEY:**
1. Open `docmind-key.pem` in a text editor
2. Copy **entire content** including:
   ```
   -----BEGIN RSA PRIVATE KEY-----
   ... (all the key content)
   -----END RSA PRIVATE KEY-----
   ```
3. Paste into GitHub secret value field

**For Other Secrets:**
- Simply paste the value as shown in the table

### Verify Secrets

After adding, you should see 4 secrets listed:
- ✅ EC2_SSH_KEY
- ✅ EC2_HOST
- ✅ GROQ_API_KEY
- ✅ ADMIN_API_KEY

---

## 🚀 Step 2: Push CI/CD Workflow to GitHub

The workflow file already exists at `.github/workflows/deploy.yml`. Now push it:

```bash
# From your local project directory
git add .github/workflows/deploy.yml
git add scripts/*.sh
git add MAINTENANCE.md CICD_SETUP.md
git commit -m "ci: add GitHub Actions deployment workflow and maintenance scripts"
git push origin main
```

**What happens next:**
- GitHub Actions will **automatically trigger** on this push
- Your first automated deployment will start
- You can watch it in real-time!

---

## 👀 Step 3: Monitor Your First Deployment

### View GitHub Actions

1. Go to: https://github.com/mohamadammar21-0518/DocMind-AI/actions
2. Click on the most recent workflow run
3. Click on the `deploy` job to see live logs

### What You'll See

The deployment process:
1. ✅ Checkout code from GitHub
2. ✅ Configure SSH connection
3. ✅ Connect to EC2 instance
4. ✅ Pull latest code
5. ✅ Build backend Docker image
6. ✅ Restart backend container
7. ✅ Build frontend Docker image
8. ✅ Restart frontend container
9. ✅ Clean up old images
10. ✅ Health check

### Success Indicators

- ✅ All steps show green checkmarks
- ✅ Deployment Summary shows your URLs
- ✅ Application accessible at http://3.26.155.209:3000

---

## 🔄 How CI/CD Works

### Automatic Deployment

```
You push code → GitHub detects change → GitHub Actions runs → 
Connects to EC2 → Pulls code → Builds images → Restarts containers → ✅ Deployed!
```

**Timeline:** Entire process takes ~5-10 minutes

### Triggering Deployment

**Automatic (Recommended):**
```bash
# Make any code change
git add .
git commit -m "feat: add new feature"
git push origin main
# 🚀 Deployment starts automatically!
```

**Manual Trigger:**
1. Go to: https://github.com/mohamadammar21-0518/DocMind-AI/actions
2. Click "Deploy to AWS EC2" workflow
3. Click "Run workflow" button
4. Select `main` branch
5. Click "Run workflow"

---

## 🛠️ Alternative Deployment Methods

### Method 1: GitHub Actions (Automated) ⭐ Recommended
**When to use:** For regular updates and team collaboration

**Pros:**
- ✅ Fully automated
- ✅ No need for SSH access from your machine
- ✅ Deployment history tracked
- ✅ Runs on GitHub servers (free)

**Cons:**
- ❌ Requires GitHub secrets setup (one-time)

---

### Method 2: Local Script (Manual)

**When to use:** Quick deployments without committing to Git

**Setup:**
```bash
# Make script executable
chmod +x scripts/deploy-local.sh

# Deploy
./scripts/deploy-local.sh
```

**Pros:**
- ✅ Fast for quick fixes
- ✅ No GitHub Actions needed
- ✅ Works offline (SSH required)

**Cons:**
- ❌ Must have SSH key locally
- ❌ Manual trigger only

---

### Method 3: Direct SSH (Manual)

**When to use:** Troubleshooting or debugging

**Commands:**
```bash
# SSH to EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# Navigate to project
cd /home/ubuntu/DocMind-AI

# Pull latest code
git pull origin main

# Rebuild and restart backend
docker build -t docmind-backend:latest ./backend
docker stop docmind-backend && docker rm docmind-backend
docker run -d --name docmind-backend --restart unless-stopped \
  -p 8080:8080 \
  -e GROQ_API_KEY="your_key" \
  -e ADMIN_API_KEY="admin_key" \
  -e CHROMA_PERSIST_DIR=/data/chroma_db \
  -v backend-data:/data \
  docmind-backend:latest

# Rebuild and restart frontend
docker build -t docmind-frontend:latest ./frontend
docker stop docmind-frontend && docker rm docmind-frontend
docker run -d --name docmind-frontend --restart unless-stopped \
  -p 3000:3000 \
  docmind-frontend:latest

# Check status
docker ps
```

**Pros:**
- ✅ Direct control
- ✅ Immediate feedback
- ✅ Can debug live

**Cons:**
- ❌ Most manual
- ❌ No deployment history
- ❌ Error-prone

---

## 📊 Monitoring & Maintenance

### View Deployment Status

**GitHub Actions Dashboard:**
- URL: https://github.com/mohamadammar21-0518/DocMind-AI/actions
- Shows: All deployments, success/failure, logs, duration

**On EC2 (SSH):**
```bash
# Container status
docker ps

# Backend logs
docker logs -f docmind-backend

# Frontend logs
docker logs -f docmind-frontend

# Resource usage
docker stats
```

### Automated Health Monitoring

**Setup on EC2 (one-time):**
```bash
# SSH to EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# Copy health check script
cp /home/ubuntu/DocMind-AI/scripts/health-check.sh /home/ubuntu/scripts/
chmod +x /home/ubuntu/scripts/health-check.sh

# Add to crontab (runs every 5 minutes)
crontab -e
# Add this line:
*/5 * * * * /home/ubuntu/scripts/health-check.sh
```

**What it does:**
- ✅ Checks if containers are running
- ✅ Verifies HTTP endpoints respond
- ✅ Auto-restarts containers if down
- ✅ Monitors disk and memory usage
- ✅ Logs everything to `/home/ubuntu/health-check.log`

**View health logs:**
```bash
ssh -i docmind-key.pem ubuntu@3.26.155.209
tail -f /home/ubuntu/health-check.log
```

---

## 🔄 Database Management

### Current Database: SQLite

**Location:** Inside Docker volume `backend-data`
- Session data: `/app/sessions.db`
- Vector embeddings: `/data/chroma_db`

**Access database:**
```bash
# SSH to EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# Access backend container
docker exec -it docmind-backend bash

# View sessions
sqlite3 /app/sessions.db "SELECT session_id, created_at FROM sessions;"

# Exit container
exit
```

### Database Backups

**Automated Daily Backup (Recommended):**

```bash
# SSH to EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# Setup backup script
cp /home/ubuntu/DocMind-AI/scripts/backup.sh /home/ubuntu/scripts/
chmod +x /home/ubuntu/scripts/backup.sh

# Add to crontab (runs daily at 3 AM)
crontab -e
# Add this line:
0 3 * * * /home/ubuntu/scripts/backup.sh
```

**Manual Backup:**
```bash
# On EC2
docker run --rm \
  -v backend-data:/data \
  -v /home/ubuntu/backups:/backup \
  ubuntu tar czf /backup/backend-$(date +%Y%m%d).tar.gz /data

# Download to local machine
scp -i docmind-key.pem ubuntu@3.26.155.209:/home/ubuntu/backups/backend-*.tar.gz ./
```

**Restore from Backup:**
```bash
# Stop backend
docker stop docmind-backend

# Restore data
docker run --rm \
  -v backend-data:/data \
  -v /home/ubuntu/backups:/backup \
  ubuntu tar xzf /backup/backend-20261206.tar.gz -C /

# Start backend
docker start docmind-backend
```

### Database Cleanup

**Remove old sessions (>30 days):**

**Option 1: API endpoint**
```bash
curl -X POST -H "X-Admin-Key: admin_Secure123321" \
  http://3.26.155.209:8080/admin/purge-old-sessions?days=30
```

**Option 2: Automated weekly (via cron)**
```bash
# Add to crontab (runs Sunday at 2 AM)
crontab -e
# Add:
0 2 * * 0 curl -s -X POST -H "X-Admin-Key: admin_Secure123321" http://localhost:8080/admin/purge-old-sessions?days=30
```

### Upgrade to PostgreSQL (Optional)

For production with multiple users, consider PostgreSQL:

**See:** `MAINTENANCE.md` → Database Management → Upgrade to PostgreSQL

**Benefits:**
- Better concurrent access
- ACID compliance
- Easier to scale
- Better performance

**Cost:** 
- RDS t3.micro: ~$15/month
- PostgreSQL in Docker: $0 (uses EC2)

---

## 🐛 Troubleshooting

### Deployment Failed

**Check GitHub Actions logs:**
1. Go to: https://github.com/mohamadammar21-0518/DocMind-AI/actions
2. Click failed workflow
3. Look for red ❌ step
4. Read error message

**Common issues:**

**1. SSH Connection Failed**
- ❌ Error: `Permission denied (publickey)`
- ✅ Fix: Verify `EC2_SSH_KEY` secret is correct

**2. Git Pull Failed**
- ❌ Error: `fatal: not a git repository`
- ✅ Fix: Ensure repo cloned on EC2 at `/home/ubuntu/DocMind-AI`

**3. Docker Build Failed**
- ❌ Error: `no space left on device`
- ✅ Fix: Clean Docker: `docker system prune -a -f`

**4. Container Won't Start**
- ❌ Error: Container exits immediately
- ✅ Fix: Check logs: `docker logs docmind-backend`

### Application Not Accessible

**1. Check Security Group**
- Ports 3000 and 8080 must be open
- Go to: EC2 Console → Security Groups → Edit inbound rules

**2. Check Container Status**
```bash
ssh -i docmind-key.pem ubuntu@3.26.155.209
docker ps
# Should show both containers running
```

**3. Check Logs**
```bash
docker logs docmind-backend --tail 50
docker logs docmind-frontend --tail 50
```

---

## 📈 Advanced Features

### Rollback to Previous Version

**Using Git:**
```bash
# SSH to EC2
cd /home/ubuntu/DocMind-AI

# View commit history
git log --oneline -n 10

# Rollback to specific commit
git checkout <commit-hash>

# Redeploy
docker-compose up -d --build
# or run deployment commands manually
```

### Blue-Green Deployment

Run old and new versions simultaneously:

```bash
# Start new version on different ports
docker run -d --name docmind-backend-new -p 8081:8080 ...
docker run -d --name docmind-frontend-new -p 3001:3000 ...

# Test new version at :3001

# If good, swap:
docker stop docmind-backend docmind-frontend
docker rm docmind-backend docmind-frontend
docker rename docmind-backend-new docmind-backend
docker rename docmind-frontend-new docmind-frontend
```

### Environment-Specific Deployments

**Staging vs Production:**

Create separate branches:
- `main` → Production (3.26.155.209)
- `staging` → Staging server (separate EC2)

Modify workflow:
```yaml
on:
  push:
    branches: [ main, staging ]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - name: Set environment
        run: |
          if [[ "${{ github.ref }}" == "refs/heads/main" ]]; then
            echo "DEPLOY_ENV=production" >> $GITHUB_ENV
            echo "EC2_HOST=${{ secrets.EC2_HOST_PROD }}" >> $GITHUB_ENV
          else
            echo "DEPLOY_ENV=staging" >> $GITHUB_ENV
            echo "EC2_HOST=${{ secrets.EC2_HOST_STAGING }}" >> $GITHUB_ENV
          fi
```

---

## 📚 Additional Resources

- **Full Maintenance Guide:** See `MAINTENANCE.md`
- **GitHub Actions Docs:** https://docs.github.com/actions
- **Docker Best Practices:** https://docs.docker.com/develop/dev-best-practices/
- **AWS EC2 Docs:** https://docs.aws.amazon.com/ec2/

---

## ✅ Quick Reference

### Essential Commands

```bash
# View deployments
https://github.com/mohamadammar21-0518/DocMind-AI/actions

# SSH to EC2
ssh -i docmind-key.pem ubuntu@3.26.155.209

# Check containers
docker ps

# View logs
docker logs -f docmind-backend

# Manual deploy from local
./scripts/deploy-local.sh

# Check application
http://3.26.155.209:3000        # Frontend
http://3.26.155.209:8080/docs   # Backend API
```

### Workflow Summary

| Action | Command | Time |
|--------|---------|------|
| Auto Deploy | `git push origin main` | 5-10 min |
| Manual Deploy | `./scripts/deploy-local.sh` | 3-5 min |
| View Logs | GitHub Actions dashboard | Instant |
| Rollback | SSH + git checkout | 5 min |
| Backup | Automated daily at 3 AM | 1-2 min |

---

**Last Updated:** December 6, 2026  
**Maintainer:** mohamadammar21-0518  
**Status:** ✅ Production Ready
