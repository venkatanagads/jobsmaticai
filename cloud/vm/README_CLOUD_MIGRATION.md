# Migrating from Laptop to Cloud VM

## When to do this
- Agent response time is too slow due to laptop CPU (no GPU)
- You need 24/7 uptime without keeping a laptop on
- You have 50+ users and need a shared AI server

## What changes when you flip DEPLOYMENT_MODE=cloud
| Setting | local | cloud (auto) |
|---------|-------|-------------|
| AGENT_HOST | 127.0.0.1 | 0.0.0.0 |
| MTLS_ENABLED | true | false |
| SCHEDULER_MODE | local | celery |
| ADMIN_AUTH_MODE | header | jwt |

**No other file changes needed.** Everything derives from that one variable.

## Step-by-step migration

### 1. Provision a VM
Cheapest options that run Llama 3.1 8B:
- Hetzner CX22: €4.15/mo (2 vCPU, 4 GB RAM) — CPU-only, slow but works
- Hetzner CX32: €9.70/mo (4 vCPU, 8 GB RAM) — recommended minimum
- AWS EC2 t3.medium: ~$30/mo
- Fly.io 8GB machine: ~$20/mo

For GPU acceleration (10x faster inference):
- Vast.ai RTX 3090: ~$0.20/hr ($15/mo at 75 hrs)
- Lambda Labs A10: $0.75/hr

### 2. Set up the VM
```bash
# SSH into your VM
ssh root@your-vm-ip

# Install Docker
curl -fsSL https://get.docker.com | sh

# Clone repo
git clone https://github.com/venkatanagads/jobsmaticai.git
cd jobsmaticai

# Create env file on the VM
mkdir -p /etc/jobsmaticai
cp agent/.env.template /etc/jobsmaticai/.env
nano /etc/jobsmaticai/.env
# Set DEPLOYMENT_MODE=cloud and all other required values
```

### 3. Set required config values for cloud mode
In `/etc/jobsmaticai/.env`:
```bash
DEPLOYMENT_MODE=cloud          # The key switch
REDIS_URL=redis://:changeme@redis:6379/0
CELERY_BROKER=redis://:changeme@redis:6379/0
ADMIN_AUTH_MODE=jwt
JWT_SECRET=generate-a-long-random-string
ADMIN_SECRET=your-admin-password
```

### 4. Get a TLS cert (free with Let's Encrypt)
```bash
apt install certbot
certbot certonly --standalone -d api.jobsmaticai.com
```

### 5. Start everything
```bash
docker compose -f cloud/vm/docker-compose.cloud.yml up -d

# Pull the AI model (one time)
docker exec jobsmaticai-ollama ollama pull llama3.1
```

### 6. Verify
```bash
curl https://api.jobsmaticai.com/health
# Should return: {"status":"ok","deployment_mode":"cloud",...}
```

## Rollback to laptop
Just flip `DEPLOYMENT_MODE=local` in your local `~/.jobsmaticai/.env` and restart the agent. The cloud VM can stay running independently.
