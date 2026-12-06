# 🧠 DocMind

> Current EC2 deployment and configuration are in [CICD_SETUP.md](CICD_SETUP.md). The legacy direct-port commands below predate the HTTPS Compose deployment.

<div align="center">
  
  ![AWS](https://img.shields.io/badge/AWS-232F3E?style=for-the-badge&logo=amazon-aws&logoColor=white)
  ![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
  ![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
  ![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)
  ![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
  
  **A production-ready containerized RAG application for intelligent PDF interaction**
  
  [Live Demo](#-live-demo) · [Features](#-features) · [Architecture](#-architecture) · [Deployment](#-deployment)

</div>

---

## 🌐 Live Demo

> **Frontend:** http://3.26.155.209:3000  
> **Backend API:** http://3.26.155.209:8080/docs  
> **Deployment:** AWS EC2 (t3.medium, ap-southeast-2 Sydney)

**Try it now!** Upload a PDF and start asking questions.

---

## 📋 Overview

DocMind is a full-stack Retrieval-Augmented Generation (RAG) application that allows users to interact with PDF documents using natural language. Built with **Groq Llama 3**, **LangChain**, and **ChromaDB**, deployed on AWS EC2 using Docker containers.

### ✨ Key Features

- **⚡ Real-time Streaming Chat** - Word-by-word streaming responses with page citations and confidence scores
- **🔍 Hybrid Retrieval** - Combines BM25 keyword search with dense vector similarity search
- **🎯 Two-Stage Reranking** - Cross-Encoder reranker with LLM fallback for low-confidence results
- **🔒 Secure Authentication** - Clerk-based authentication with per-user session isolation
- **🛡️ Rate Limiting** - Sliding window per-IP protection against abuse
- **📊 Query Observability** - Comprehensive JSONL logging for debugging and analytics
- **🎙️ Voice Support** - Browser-based dictation and Text-to-Speech integration
- **📝 Smart Outputs** - Generate summaries, study notes, and auto-suggested questions
- **💾 Persistent Storage** - ChromaDB vector store with volume mounting for data persistence

---

## 🏗 Architecture

### System Design

```
User Browser
    ↓
Frontend Container (React + Vite + nginx)
    ↓ HTTP API Calls
Backend Container (FastAPI + Python)
    ├── RAG Engine (LangChain)
    ├── Vector Database (ChromaDB)
    ├── BM25 + Semantic Search
    ├── Cross-Encoder Reranking
    └── LLM API (Groq)
```

### Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 18, Vite, Framer Motion, react-pdf, Clerk Auth |
| **Backend** | FastAPI, Uvicorn, Python 3.11 |
| **LLM** | Groq API (Llama 3 70B) |
| **RAG Framework** | LangChain, ChromaDB, sentence-transformers |
| **Embeddings** | sentence-transformers (all-MiniLM-L6-v2) |
| **Retrieval** | BM25 (rank-bm25) + Vector Cosine Similarity |
| **Reranking** | Cross-Encoder + Groq LLM fallback |
| **Storage** | SQLite (sessions), ChromaDB (vectors), Docker volumes |
| **Containerization** | Docker, Docker Compose |
| **Deployment** | AWS EC2 (t3.medium), Ubuntu 22.04 |
| **Networking** | nginx reverse proxy, AWS Security Groups |

---

## 🚀 Local Development

### Prerequisites

- Python 3.11+
- Node.js 18+
- Docker Desktop
- [Groq API Key](https://console.groq.com/keys) (free)
- [Clerk Account](https://clerk.com) (free)

### 1. Backend Setup

```bash
cd backend
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Mac/Linux

pip install -r requirements.txt
```

Create `backend/.env`:
```env
GROQ_API_KEY=your_groq_key_here
DATABASE_URL=sqlite:///./sessions.db
CHROMA_PERSIST_DIR=./chroma_db
ADMIN_API_KEY=your_admin_key_here
```

Run the server:
```bash
uvicorn main:app --reload --port 8000
```

### 2. Frontend Setup

```bash
cd frontend
npm install
```

Create `frontend/.env.local`:
```env
VITE_API_URL=http://localhost:8000
VITE_CLERK_PUBLISHABLE_KEY=your_clerk_key_here
```

Run the dev server:
```bash
npm run dev
```

Navigate to **http://localhost:5173**

---

## 🐳 Docker Development

### Run with Docker Compose

Create `docker-compose.yml`:

```yaml
version: '3.8'

services:
  backend:
    build: ./backend
    ports:
      - "8000:8080"
    environment:
      - GROQ_API_KEY=${GROQ_API_KEY}
      - ADMIN_API_KEY=${ADMIN_API_KEY}
      - CHROMA_PERSIST_DIR=/data/chroma_db
      - USE_LOCAL_MODELS=true
    volumes:
      - backend-data:/data
    restart: unless-stopped

  frontend:
    build:
      context: ./frontend
      args:
        - VITE_API_URL=http://localhost:8000
        - VITE_CLERK_PUBLISHABLE_KEY=${VITE_CLERK_PUBLISHABLE_KEY}
    ports:
      - "3000:8080"
    depends_on:
      - backend
    restart: unless-stopped

volumes:
  backend-data:
```

Create `.env`:
```env
GROQ_API_KEY=your_groq_key_here
ADMIN_API_KEY=admin_secure_key_here
VITE_CLERK_PUBLISHABLE_KEY=your_clerk_key_here
```

Run:
```bash
docker-compose up -d
docker-compose logs -f
```

Access:
- Frontend: http://localhost:3000
- Backend: http://localhost:8000/docs

---

## ☁️ AWS EC2 Deployment

### Architecture Overview

The production deployment runs on a single AWS EC2 instance with:
- **Instance Type:** t3.medium (4GB RAM, 2 vCPU)
- **Storage:** 40GB EBS gp3 volume
- **Region:** ap-southeast-2 (Sydney)
- **OS:** Ubuntu 22.04 LTS
- **Containers:** 2 Docker containers (backend + frontend)

### Prerequisites

- AWS Account
- AWS CLI configured
- EC2 key pair
- Security Groups configured (ports 22, 8080, 3000)

### Step-by-Step Deployment

#### 1. Launch EC2 Instance

```bash
# Launch t3.medium instance
aws ec2 run-instances \
  --image-id ami-0c55b159cbfafe1f0 \  # Ubuntu 22.04 LTS
  --instance-type t3.medium \
  --key-name your-key-pair \
  --security-group-ids sg-xxxxx \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":40}}]' \
  --region ap-southeast-2
```

#### 2. Connect to EC2

```bash
# Via SSH
ssh -i "your-key.pem" ubuntu@YOUR_EC2_PUBLIC_IP

# Or use EC2 Instance Connect (browser-based)
```

#### 3. Install Docker

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Add user to docker group
sudo usermod -aG docker ubuntu
newgrp docker

# Verify
docker --version
```

#### 4. Clone Repository

```bash
git clone https://github.com/mohamadammar21-0518/DocMind-AI.git
cd DocMind-AI
```

#### 5. Build Backend

```bash
cd backend
docker build -t docmind-backend .
cd ..
```

#### 6. Build Frontend

```bash
cd frontend
docker build \
  --build-arg VITE_API_URL="http://YOUR_EC2_IP:8080" \
  --build-arg VITE_CLERK_PUBLISHABLE_KEY="your_clerk_key" \
  -t docmind-frontend .
cd ..
```

#### 7. Run Containers

```bash
# Run backend
docker run -d \
  --name docmind-backend \
  --restart unless-stopped \
  -p 8080:8080 \
  -e GROQ_API_KEY="your_groq_key" \
  -e ADMIN_API_KEY="your_admin_key" \
  -e CHROMA_PERSIST_DIR="/data/chroma_db" \
  -e USE_LOCAL_MODELS="true" \
  -v backend-data:/data \
  docmind-backend:latest

# Run frontend
docker run -d \
  --name docmind-frontend \
  --restart unless-stopped \
  -p 3000:8080 \
  docmind-frontend:latest
```

#### 8. Configure Security Group

**Inbound Rules:**
- **SSH:** Port 22, Source: Your IP
- **Backend API:** Port 8080, Source: 0.0.0.0/0
- **Frontend:** Port 3000, Source: 0.0.0.0/0

#### 9. Verify Deployment

```bash
# Check containers
docker ps

# Check logs
docker logs docmind-backend
docker logs docmind-frontend

# Test locally
curl http://localhost:8080/docs
curl http://localhost:3000
```

#### 10. Access Application

- **Frontend:** `http://YOUR_EC2_IP:3000`
- **Backend API:** `http://YOUR_EC2_IP:8080/docs`

---

## 📊 API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/docs` | GET | Interactive Swagger API documentation |
| `/upload` | POST | Upload and index PDF into ChromaDB |
| `/chat/stream` | POST | Streaming Q&A with Server-Sent Events |
| `/summarize` | POST | Generate map-reduce document summary |
| `/study-notes` | POST | Create structured study notes |
| `/session/{id}` | GET | Retrieve session state and chat history |
| `/admin/query-logs` | GET | Fetch query logs (requires admin key) |

### Example Usage

```bash
# Upload PDF
curl -X POST "http://3.26.155.209:8080/upload" \
  -H "Content-Type: multipart/form-data" \
  -F "file=@document.pdf" \
  -F "user_id=user123" \
  -F "groq_api_key=your_key"

# Stream chat
curl -X POST "http://3.26.155.209:8080/chat/stream" \
  -H "Content-Type: application/json" \
  -d '{"user_id":"user123","session_id":"sess1","query":"What is this document about?"}'
```

---

## 💰 Cost Analysis

### AWS EC2 Deployment

**Instance:** t3.medium
- **Hourly:** $0.0416/hour
- **Monthly:** ~$30/month
- **With $100 credits:** ~3.3 months free

**Storage:** 40GB EBS gp3
- **Monthly:** ~$3.20/month

**Data Transfer:**
- First 100GB/month: Free
- Beyond: $0.09/GB

**Total Monthly Cost:** ~$33/month

### Free Tier Eligibility

New AWS accounts get:
- 750 hours/month of t2.micro (12 months) - not used here
- $100 in credits (applied to this deployment)

---

## 🔐 Security Best Practices

✅ **Environment Variables:** All secrets stored as env vars, never hardcoded  
✅ **API Keys:** Groq and Clerk keys secured via environment  
✅ **Rate Limiting:** Per-IP sliding window protection  
✅ **Input Validation:** FastAPI Pydantic models validate all inputs  
✅ **CORS:** Configured for frontend origin only  
✅ **Security Groups:** Minimal port exposure (only 22, 8080, 3000)  
✅ **Docker Volumes:** Persistent data isolated from containers  
✅ **Health Checks:** `/docs` endpoint for monitoring  
✅ **Logging:** Comprehensive query logging for audit trails

---

## 📈 Monitoring & Maintenance

### Check Container Status

```bash
# List running containers
docker ps

# View logs
docker logs -f docmind-backend
docker logs -f docmind-frontend

# Container resource usage
docker stats
```

### Restart Containers

```bash
docker restart docmind-backend
docker restart docmind-frontend
```

### Update Application

```bash
# Pull latest code
cd ~/DocMind-AI
git pull

# Rebuild and restart
docker stop docmind-backend docmind-frontend
docker rm docmind-backend docmind-frontend

# Rebuild images
cd backend && docker build -t docmind-backend . && cd ..
cd frontend && docker build --build-arg VITE_API_URL="http://3.26.155.209:8080" --build-arg VITE_CLERK_PUBLISHABLE_KEY="your_key" -t docmind-frontend . && cd ..

# Run containers again (same commands as step 7)
```

### Backup Data

```bash
# Backup ChromaDB volume
docker run --rm -v backend-data:/data -v $(pwd):/backup ubuntu tar czf /backup/backend-data.tar.gz /data

# Restore
docker run --rm -v backend-data:/data -v $(pwd):/backup ubuntu tar xzf /backup/backend-data.tar.gz -C /
```

---

## 🛠️ Troubleshooting

### Backend Won't Start

```bash
# Check logs
docker logs docmind-backend

# Common issues:
# - Invalid GROQ_API_KEY
# - Port 8080 already in use
# - Insufficient memory
```

### Frontend Can't Reach Backend

```bash
# Verify backend is accessible
curl http://YOUR_EC2_IP:8080/docs

# Check VITE_API_URL is correct (baked into image at build time)
# If wrong, rebuild frontend with correct URL
```

### Out of Disk Space

```bash
# Check disk usage
df -h

# Clean Docker resources
docker system prune -a -f

# Remove unused volumes
docker volume prune
```

### Container Memory Issues

```bash
# Check memory usage
docker stats

# If backend OOMs, upgrade to larger instance (t3.large)
```

---

## 🚧 Future Enhancements

- [ ] **HTTPS/SSL:** Add Let's Encrypt SSL certificates via Caddy or nginx
- [ ] **Custom Domain:** Point domain to EC2 Elastic IP
- [ ] **Load Balancer:** Add ALB for high availability
- [ ] **Auto-scaling:** Implement Auto Scaling Group for traffic spikes
- [ ] **CI/CD:** GitHub Actions for automated deployments
- [ ] **Monitoring:** CloudWatch metrics and alarms
- [ ] **Database:** Migrate to RDS PostgreSQL for production
- [ ] **CDN:** CloudFront for frontend static assets
- [ ] **Backup:** Automated S3 backups for ChromaDB data
- [ ] **Multi-region:** Deploy to multiple AWS regions

---

## 📚 Learning Resources

- [Docker Documentation](https://docs.docker.com/)
- [AWS EC2 Guide](https://docs.aws.amazon.com/ec2/)
- [FastAPI Docs](https://fastapi.tiangolo.com/)
- [LangChain Docs](https://python.langchain.com/)
- [Groq API](https://console.groq.com/docs)
- [Clerk Authentication](https://clerk.com/docs)

---

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the **MIT License** - see the [LICENSE](LICENSE) file for details.

---

## 👨‍💻 Author

**Mohamad Ammar**  
GitHub: [@mohamadammar21-0518](https://github.com/mohamadammar21-0518)

---

## 🙏 Acknowledgments

- **Groq** for fast LLM inference
- **LangChain** for RAG framework
- **Clerk** for authentication
- **FastAPI** for backend framework
- **React** for frontend framework
- **AWS** for cloud infrastructure

---

<div align="center">
  <sub>Built with ❤️ using FastAPI, React, Docker, and AWS</sub>
</div>
#   t e s t   d e p l o y m e n t  
 