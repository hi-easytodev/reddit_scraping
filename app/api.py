"""
HTTP API endpoints for n8n integration and job management.
"""

import os
import uuid
from datetime import datetime
from typing import Dict, Any, Optional
from functools import wraps
from threading import Thread
import time

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS

from app.logger import setup_logger
from app.scraper_engine import RedditScraperEngine
from app.supabase_client import SupabaseClient
from app.utils import load_json_config, save_json_config

logger = setup_logger(__name__)

# Initialize Flask app
app = Flask(__name__, template_folder='../templates', static_folder='../static')
CORS(app)

# Job storage (in production, use Redis or database)
jobs: Dict[str, Dict[str, Any]] = {}


def require_api_key(f):
    """Decorator to require API key for endpoints."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key = request.headers.get('X-API-Key')
        expected_key = os.getenv('WEBHOOK_SECRET', 'your-secret-key-here')

        if not api_key or api_key != expected_key:
            logger.warning(f"Unauthorized API access attempt from {request.remote_addr}")
            return jsonify({'error': 'Unauthorized', 'message': 'Invalid or missing API key'}), 401

        return f(*args, **kwargs)
    return decorated_function


def run_scraping_job(job_id: str, subreddits: Optional[list], time_filter: str, force_full_scrape: bool):
    """
    Background function to run scraping job.

    Args:
        job_id: Job identifier
        subreddits: List of subreddits to scrape
        time_filter: Time filter for posts
        force_full_scrape: Whether to ignore last scrape date
    """
    try:
        jobs[job_id]['status'] = 'running'
        jobs[job_id]['start_time'] = datetime.utcnow().isoformat()

        logger.info(f"Starting scraping job {job_id}")

        # Initialize scraper
        scraper = RedditScraperEngine()

        # Run scraping
        result = scraper.scrape_multiple_subreddits(
            subreddit_names=subreddits,
            time_filter=time_filter,
            force_full_scrape=force_full_scrape
        )

        # Update job status
        jobs[job_id]['status'] = 'completed'
        jobs[job_id]['end_time'] = datetime.utcnow().isoformat()
        jobs[job_id]['result'] = result
        jobs[job_id]['posts_collected'] = result.get('total_posts_collected', 0)
        jobs[job_id]['errors'] = [
            r.get('error', '') for r in result.get('results', [])
            if r.get('status') == 'failed'
        ]

        logger.info(f"Job {job_id} completed successfully")

    except Exception as e:
        logger.error(f"Job {job_id} failed: {e}")
        jobs[job_id]['status'] = 'failed'
        jobs[job_id]['end_time'] = datetime.utcnow().isoformat()
        jobs[job_id]['error'] = str(e)


# ==================== API Endpoints ====================

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    return jsonify({
        'status': 'healthy',
        'service': 'reddit-scraper',
        'timestamp': datetime.utcnow().isoformat(),
        'version': '1.0.0'
    })


@app.route('/api/scrape', methods=['POST'])
@require_api_key
def start_scrape():
    """
    Start a new scraping job.

    Request body:
        {
            "subreddits": ["tax", "smallbusiness"],  // optional
            "time_filter": "week",  // week/month/year/all
            "force_full_scrape": false
        }

    Returns:
        Job information with job_id for status tracking
    """
    try:
        data = request.get_json() or {}

        subreddits = data.get('subreddits')
        time_filter = data.get('time_filter', 'week')
        force_full_scrape = data.get('force_full_scrape', False)

        # Validate time_filter
        valid_filters = ['day', 'week', 'month', 'year', 'all']
        if time_filter not in valid_filters:
            return jsonify({
                'error': 'Invalid time_filter',
                'message': f'time_filter must be one of: {", ".join(valid_filters)}'
            }), 400

        # Generate job ID
        job_id = str(uuid.uuid4())

        # Create job record
        jobs[job_id] = {
            'job_id': job_id,
            'status': 'queued',
            'subreddits': subreddits or 'all from config',
            'time_filter': time_filter,
            'force_full_scrape': force_full_scrape,
            'created_at': datetime.utcnow().isoformat(),
            'progress': 0,
            'current_subreddit': None,
            'posts_collected': 0,
            'errors': []
        }

        # Start background job
        thread = Thread(
            target=run_scraping_job,
            args=(job_id, subreddits, time_filter, force_full_scrape)
        )
        thread.daemon = True
        thread.start()

        # Estimate duration
        num_subreddits = len(subreddits) if subreddits else 6
        estimated_minutes = num_subreddits * 3  # ~3 minutes per subreddit

        logger.info(f"Started scraping job {job_id}")

        return jsonify({
            'job_id': job_id,
            'status': 'started',
            'subreddits_queued': num_subreddits,
            'estimated_duration': f'{estimated_minutes}-{estimated_minutes + 5} minutes'
        }), 202

    except Exception as e:
        logger.error(f"Failed to start scrape job: {e}")
        return jsonify({
            'error': 'Failed to start scrape',
            'message': str(e)
        }), 500


@app.route('/api/scrape/status/<job_id>', methods=['GET'])
def get_scrape_status(job_id: str):
    """
    Get status of a scraping job.

    Args:
        job_id: Job identifier

    Returns:
        Job status information
    """
    if job_id not in jobs:
        return jsonify({
            'error': 'Job not found',
            'message': f'No job found with ID: {job_id}'
        }), 404

    job = jobs[job_id]

    response = {
        'job_id': job_id,
        'status': job['status'],
        'created_at': job['created_at'],
        'subreddits': job['subreddits'],
        'time_filter': job['time_filter'],
        'posts_collected': job.get('posts_collected', 0),
        'errors': job.get('errors', [])
    }

    if 'start_time' in job:
        response['start_time'] = job['start_time']
    if 'end_time' in job:
        response['end_time'] = job['end_time']
    if 'result' in job:
        response['result'] = job['result']
    if 'error' in job:
        response['error'] = job['error']

    return jsonify(response)


@app.route('/api/scrape/jobs', methods=['GET'])
@require_api_key
def list_jobs():
    """
    List all scraping jobs.

    Returns:
        List of all jobs
    """
    return jsonify({
        'total_jobs': len(jobs),
        'jobs': list(jobs.values())
    })


@app.route('/api/config/subreddits', methods=['GET'])
@require_api_key
def get_subreddits():
    """Get configured subreddits."""
    try:
        config_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'subreddits.json')
        config = load_json_config(config_path)
        return jsonify(config)
    except Exception as e:
        logger.error(f"Failed to get subreddits config: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/config/subreddits', methods=['POST'])
@require_api_key
def update_subreddits():
    """
    Update subreddits configuration.

    Request body:
        {
            "subreddits": [
                {"name": "tax", "time_filter": "week", "enabled": true},
                ...
            ]
        }
    """
    try:
        data = request.get_json()
        config_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'subreddits.json')

        if save_json_config(config_path, data):
            logger.info("Subreddits configuration updated")
            return jsonify({'status': 'success', 'message': 'Configuration updated'})
        else:
            return jsonify({'error': 'Failed to save configuration'}), 500

    except Exception as e:
        logger.error(f"Failed to update subreddits config: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/stats/<subreddit>', methods=['GET'])
def get_subreddit_stats(subreddit: str):
    """
    Get statistics for a subreddit.

    Args:
        subreddit: Subreddit name

    Returns:
        Statistics dictionary
    """
    try:
        supabase = SupabaseClient()
        stats = supabase.get_subreddit_statistics(subreddit)
        return jsonify(stats)
    except Exception as e:
        logger.error(f"Failed to get stats for r/{subreddit}: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== Web Interface ====================

@app.route('/')
def index():
    """Main dashboard page."""
    return render_template('index.html')


@app.route('/config')
def config_page():
    """Configuration page."""
    return render_template('config.html')


# ==================== Error Handlers ====================

@app.errorhandler(404)
def not_found(e):
    """Handle 404 errors."""
    return jsonify({'error': 'Not found', 'message': str(e)}), 404


@app.errorhandler(500)
def internal_error(e):
    """Handle 500 errors."""
    logger.error(f"Internal server error: {e}")
    return jsonify({'error': 'Internal server error', 'message': str(e)}), 500


# ==================== Main ====================

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('FLASK_DEBUG', 'false').lower() == 'true'

    logger.info(f"Starting Reddit Scraper API on port {port}")
    app.run(host='0.0.0.0', port=port, debug=debug)
