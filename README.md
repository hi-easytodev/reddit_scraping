# Reddit Scraper System

> Production-ready Reddit scraping system with n8n integration, incremental updates, and Supabase storage.

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Flask](https://img.shields.io/badge/Flask-3.0+-green.svg)](https://flask.palletsprojects.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-blue.svg)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Table of Contents

- [Features](#features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [API Documentation](#api-documentation)
- [n8n Integration](#n8n-integration)
- [Development](#development)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)

## Features

### Core Functionality
- **Incremental Scraping**: Automatically tracks last scrape date per subreddit to avoid duplicates
- **Batch Processing**: Intelligent batch insertion to Supabase with configurable batch sizes
- **Error Handling**: Retry mechanisms with exponential backoff for resilient operation
- **Progress Tracking**: Real-time job status monitoring via REST API
- **Expert Detection**: Identifies posts with expert advice based on flair analysis

### Integration & Automation
- **n8n Workflows**: Pre-built workflows for scheduled scraping
- **REST API**: Complete API for job management and configuration
- **Web Dashboard**: User-friendly interface for configuration and monitoring
- **Docker Support**: One-command deployment with docker-compose

### Data Management
- **Supabase Integration**: Direct integration with Supabase for data storage
- **Configurable Keywords**: Customizable search keywords via JSON config
- **Dynamic Subreddits**: Add/remove subreddits without code changes
- **Statistics Dashboard**: View scraping statistics per subreddit

## Architecture

```
reddit-scraper-system/
├── app/
│   ├── __init__.py              # Package initialization
│   ├── api.py                   # Flask API endpoints
│   ├── scraper_engine.py        # Core scraping logic
│   ├── supabase_client.py       # Supabase integration
│   ├── logger.py                # Logging configuration
│   └── utils.py                 # Utility functions
├── config/
│   ├── subreddits.json          # Subreddit configuration
│   └── keywords.json            # Search keywords
├── n8n_workflows/
│   └── reddit_scraper_weekly.json  # n8n workflow template
├── templates/
│   ├── base.html                # Base template
│   ├── index.html               # Dashboard
│   └── config.html              # Configuration page
├── logs/                        # Application logs
├── Dockerfile                   # Docker image definition
├── docker-compose.yml           # Docker compose configuration
├── requirements.txt             # Python dependencies
└── README.md                    # This file
```

## Quick Start

### Prerequisites

- Python 3.11+ (for local development)
- Docker & Docker Compose (for containerized deployment)
- Reddit API credentials
- Supabase account and project

### Option 1: Docker Deployment (Recommended)

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd reddit_scraping
   ```

2. **Configure environment variables**
   ```bash
   cp .env.template .env
   # Edit .env with your credentials (see Configuration section)
   nano .env
   ```

3. **Start the services**
   ```bash
   docker-compose up -d
   ```

4. **Access the dashboard**
   - Web Dashboard: http://localhost:5000
   - n8n Interface: http://localhost:5678 (admin/admin123)
   - Health Check: http://localhost:5000/health

### Option 2: Local Development

1. **Create virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment**
   ```bash
   cp .env.template .env
   # Edit .env with your credentials
   ```

4. **Run the application**
   ```bash
   python -m app.api
   ```

## Configuration

### 1. Reddit API Credentials

**How to obtain:**

1. Go to https://www.reddit.com/prefs/apps
2. Click **"create app"** or **"create another app"**
3. Fill in the form:
   - **name**: `Reddit Scraper Bot` (or any name)
   - **type**: Select **"script"**
   - **redirect uri**: `http://localhost:8080`
4. Click **"create app"**
5. Copy your credentials:
   - **CLIENT_ID**: String under "personal use script"
   - **CLIENT_SECRET**: String labeled "secret"

**Add to .env:**
```bash
REDDIT_CLIENT_ID=your_client_id_here
REDDIT_CLIENT_SECRET=your_secret_here
REDDIT_USER_AGENT=RedditScraperBot/1.0
```

### 2. Supabase Credentials

**How to obtain:**

1. Go to your Supabase project dashboard
2. Navigate to **Settings** (gear icon) → **API**
3. Copy the following:
   - **Project URL**: Your Supabase project URL
   - **anon/public key**: The anon public API key

**Database Setup:**

Create a table named `reddit_discussions` with this schema:

```sql
CREATE TABLE reddit_discussions (
    post_id TEXT PRIMARY KEY,
    source_identifier TEXT NOT NULL,
    discussion_data JSONB NOT NULL,
    has_expert_advice BOOLEAN DEFAULT FALSE,
    post_author_name TEXT,
    post_created_date TIMESTAMPTZ NOT NULL,
    comments_count INTEGER DEFAULT 0,
    post_upvotes INTEGER DEFAULT 0,
    batch_id TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Create indexes for better performance
CREATE INDEX idx_source_identifier ON reddit_discussions(source_identifier);
CREATE INDEX idx_post_created_date ON reddit_discussions(post_created_date DESC);
CREATE INDEX idx_batch_id ON reddit_discussions(batch_id);
CREATE INDEX idx_has_expert_advice ON reddit_discussions(has_expert_advice) WHERE has_expert_advice = TRUE;
```

**Add to .env:**
```bash
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your_anon_public_key_here
SUPABASE_TABLE=reddit_discussions
SUPABASE_BATCH_SIZE=25
```

### 3. Webhook Secret

Generate a secure webhook secret for n8n authentication:

```bash
openssl rand -hex 32
```

Add to .env:
```bash
WEBHOOK_SECRET=your_generated_secret_here
```

### 4. Subreddit Configuration

Edit `config/subreddits.json`:

```json
{
  "subreddits": [
    {
      "name": "tax",
      "time_filter": "week",
      "enabled": true,
      "description": "General tax discussions"
    },
    {
      "name": "smallbusiness",
      "time_filter": "week",
      "enabled": true,
      "description": "Small business discussions"
    }
  ]
}
```

### 5. Keywords Configuration

Edit `config/keywords.json`:

```json
{
  "keywords": [
    "self employment tax",
    "1099-NEC",
    "Schedule C",
    "quarterly estimated tax"
  ]
}
```

## API Documentation

### Authentication

All protected endpoints require an API key in the `X-API-Key` header:

```bash
X-API-Key: your_webhook_secret
```

### Endpoints

#### Health Check
```http
GET /health
```

Response:
```json
{
  "status": "healthy",
  "service": "reddit-scraper",
  "timestamp": "2025-11-18T12:00:00Z",
  "version": "1.0.0"
}
```

#### Start Scraping Job
```http
POST /api/scrape
X-API-Key: your_webhook_secret
Content-Type: application/json

{
  "subreddits": ["tax", "smallbusiness"],
  "time_filter": "week",
  "force_full_scrape": false
}
```

Response:
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "started",
  "subreddits_queued": 2,
  "estimated_duration": "6-11 minutes"
}
```

#### Get Job Status
```http
GET /api/scrape/status/{job_id}
```

Response:
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "posts_collected": 234,
  "created_at": "2025-11-18T12:00:00Z",
  "end_time": "2025-11-18T12:15:23Z",
  "result": {
    "total_posts_collected": 234,
    "total_inserted": 234,
    "total_failed": 0
  }
}
```

#### Get Subreddit Statistics
```http
GET /api/stats/{subreddit}
```

Response:
```json
{
  "subreddit": "tax",
  "total_posts": 1250,
  "expert_posts": 345,
  "expert_percentage": 27.6,
  "oldest_post_date": "2024-11-01T00:00:00Z",
  "newest_post_date": "2025-11-18T12:00:00Z"
}
```

### Full API Documentation

Complete OpenAPI/Swagger documentation available at: `docs/api_documentation.yaml`

View it with Swagger UI:
```bash
docker run -p 8080:8080 -e SWAGGER_JSON=/docs/api_documentation.yaml \
  -v $(pwd)/docs:/docs swaggerapi/swagger-ui
```

## n8n Integration

### Setup n8n Workflow

1. **Access n8n** (if using docker-compose):
   ```
   http://localhost:5678
   Login: admin / admin123
   ```

2. **Import workflow**:
   - Go to **Workflows** → **Import from File**
   - Select `n8n_workflows/reddit_scraper_weekly.json`

3. **Configure credentials**:
   - Edit the **"Start Reddit Scraping"** node
   - Set the API key header to your `WEBHOOK_SECRET`

4. **Customize schedule**:
   - Edit **"Schedule Trigger"** node
   - Default: Every Monday at 9:00 AM UTC
   - Cron expression: `0 9 * * 1`

5. **Optional: Add notifications**:
   - Configure **Slack** nodes with your webhook URL
   - Or replace with **Email** / **Discord** / **Telegram** nodes

### Manual Trigger via n8n

```bash
curl -X POST http://localhost:5000/api/scrape \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your_webhook_secret" \
  -d '{
    "time_filter": "week"
  }'
```

### Workflow Features

- **Automatic Scheduling**: Runs weekly by default
- **Status Polling**: Checks job status every 60 seconds
- **Retry Logic**: Continues polling if job is still running
- **Notifications**: Sends success/failure notifications
- **Error Handling**: Captures and reports errors

## Development

### Project Structure

```python
app/
├── api.py              # Flask routes and endpoints
├── scraper_engine.py   # Reddit scraping logic
├── supabase_client.py  # Database operations
├── logger.py           # Logging setup
└── utils.py            # Helper functions
```

### Key Components

#### ScraperEngine
```python
from app.scraper_engine import RedditScraperEngine

scraper = RedditScraperEngine()
result = scraper.scrape_subreddit('tax', time_filter='week')
```

#### SupabaseClient
```python
from app.supabase_client import SupabaseClient

client = SupabaseClient()
last_date = client.get_last_scrape_date('tax')
inserted, failed = client.insert_records_batch(records)
```

### Running Tests

```bash
pytest tests/ -v --cov=app
```

### Code Formatting

```bash
black app/
flake8 app/
```

## Deployment

### Production Deployment with Docker

1. **Update docker-compose.yml** for production:
   ```yaml
   services:
     reddit-scraper:
       restart: always
       environment:
         - FLASK_DEBUG=false
         - LOG_LEVEL=INFO
   ```

2. **Use environment-specific .env**:
   ```bash
   cp .env.template .env.production
   # Configure production credentials
   ```

3. **Deploy**:
   ```bash
   docker-compose -f docker-compose.yml up -d
   ```

### Health Monitoring

Set up health check monitoring:

```bash
# Add to crontab
*/5 * * * * curl -f http://localhost:5000/health || alert_script.sh
```

### Logs

View logs in real-time:

```bash
# Docker
docker-compose logs -f reddit-scraper

# Local
tail -f logs/reddit_scraper.log
```

### Backup Strategy

1. **Supabase**: Automatic backups via Supabase dashboard
2. **Logs**: Rotate logs weekly, keep 4 weeks
3. **Configuration**: Version control with Git

## Troubleshooting

### Common Issues

#### 1. "Unauthorized" API Error

**Problem**: 401 Unauthorized when calling API

**Solution**:
- Verify `WEBHOOK_SECRET` in `.env` matches the API key you're using
- Check `X-API-Key` header is set correctly

#### 2. Reddit Rate Limiting

**Problem**: "Too many requests" from Reddit API

**Solution**:
- Reduce `POST_LIMIT_PER_KEYWORD` in `.env`
- Add delays between requests
- Use multiple Reddit accounts/apps

#### 3. Supabase Timeout

**Problem**: `statement timeout` when inserting data

**Solution**:
- Reduce `SUPABASE_BATCH_SIZE` (default: 25)
- Check Supabase plan limits
- Optimize database indexes

#### 4. No New Posts Collected

**Problem**: Scraping completes but 0 posts collected

**Solution**:
- Check last scrape date: `GET /api/stats/{subreddit}`
- Use `force_full_scrape: true` to ignore last date
- Verify keywords match subreddit content

#### 5. Docker Container Won't Start

**Problem**: Container exits immediately

**Solution**:
```bash
# Check logs
docker-compose logs reddit-scraper

# Verify .env file exists
ls -la .env

# Test configuration
docker-compose config
```

### Debug Mode

Enable debug logging:

```bash
# .env
LOG_LEVEL=DEBUG
FLASK_DEBUG=true
```

### Getting Help

1. Check logs: `logs/reddit_scraper.log`
2. Review API documentation: `docs/api_documentation.yaml`
3. Test health endpoint: `curl http://localhost:5000/health`

## Performance Optimization

### Recommended Settings

For optimal performance with tax-related subreddits:

```bash
# .env
POST_LIMIT_PER_KEYWORD=40
SUPABASE_BATCH_SIZE=25
```

### Scaling

**Vertical Scaling**: Increase Docker container resources
```yaml
services:
  reddit-scraper:
    deploy:
      resources:
        limits:
          cpus: '2'
          memory: 2G
```

**Horizontal Scaling**: Run multiple instances for different subreddit groups

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Acknowledgments

- [PRAW](https://praw.readthedocs.io/) - Python Reddit API Wrapper
- [Supabase](https://supabase.com/) - Backend as a Service
- [n8n](https://n8n.io/) - Workflow Automation
- [Flask](https://flask.palletsprojects.com/) - Web Framework

## Support

For issues, questions, or contributions, please open an issue on GitHub.

---

**Built with ❤️ for efficient Reddit data collection**
