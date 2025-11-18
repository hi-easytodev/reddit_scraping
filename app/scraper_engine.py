"""
Core Reddit scraping engine with incremental updates and error handling.
"""

import os
import praw
from typing import Dict, List, Optional, Any, Set
from datetime import datetime, timezone, timedelta
from pathlib import Path
import time

from app.logger import setup_logger
from app.utils import (
    retry_with_backoff,
    generate_batch_id,
    load_json_config,
    sanitize_subreddit_name,
    create_progress_bar
)
from app.supabase_client import SupabaseClient

logger = setup_logger(__name__)


class RedditScraperEngine:
    """Main Reddit scraping engine with incremental updates."""

    def __init__(self, config_dir: Optional[str] = None):
        """
        Initialize Reddit scraper engine.

        Args:
            config_dir: Path to configuration directory (defaults to ../config)
        """
        if config_dir is None:
            config_dir = str(Path(__file__).parent.parent / 'config')

        self.config_dir = config_dir

        # Load configurations
        self.keywords = self._load_keywords()
        self.subreddits_config = self._load_subreddits()
        self.expert_flairs = self._load_expert_flairs()

        # Initialize clients
        self.reddit = self._initialize_reddit()
        self.supabase = SupabaseClient()

        # Scraping parameters
        self.post_limit_per_keyword = int(os.getenv('POST_LIMIT_PER_KEYWORD', '40'))

        # Job state
        self.current_job: Optional[Dict[str, Any]] = None

        logger.info("Reddit scraper engine initialized")

    def _load_keywords(self) -> List[str]:
        """Load search keywords from configuration."""
        keywords_file = Path(self.config_dir) / 'keywords.json'

        if keywords_file.exists():
            config = load_json_config(str(keywords_file))
            keywords = config.get('keywords', [])
            logger.info(f"Loaded {len(keywords)} keywords from config")
            return keywords
        else:
            # Default keywords
            logger.warning("Keywords config not found, using defaults")
            return [
                'self employment tax', '1099-NEC', 'Schedule C', 'quarterly estimated tax',
                'sole proprietor', 'freelancer tax', 'independent contractor tax',
                'gig worker tax', 'estimated payments', '1099-K', 'LLC vs S-Corp',
                'single member LLC', 'S-Corp election', 'reasonable salary S-Corp',
                'partnership tax', 'Form 1065', 'Schedule K-1', 'business expenses',
                'home office deduction', 'qualified business income', 'QBI deduction',
                'vehicle expenses', 'mileage deduction', 'depreciation', 'Section 179',
                'startup costs', 'health insurance deduction', 'SEP IRA', 'Solo 401k',
                'SIMPLE IRA', 'IRS notice CP2000', 'audit help', 'underpayment penalty',
                'back taxes', 'tax debt', 'penalty abatement', 'offer in compromise',
                'payroll tax', 'W-2 vs 1099', 'hiring employee', 'contractor vs employee'
            ]

    def _load_subreddits(self) -> Dict[str, Any]:
        """Load subreddits configuration."""
        subreddits_file = Path(self.config_dir) / 'subreddits.json'

        if subreddits_file.exists():
            config = load_json_config(str(subreddits_file))
            logger.info(f"Loaded configuration for {len(config.get('subreddits', []))} subreddits")
            return config
        else:
            # Default subreddits
            logger.warning("Subreddits config not found, using defaults")
            return {
                "subreddits": [
                    {"name": "tax", "time_filter": "week", "enabled": True},
                    {"name": "taxpros", "time_filter": "week", "enabled": True},
                    {"name": "smallbusiness", "time_filter": "week", "enabled": True},
                    {"name": "Entrepreneur", "time_filter": "week", "enabled": True},
                    {"name": "freelance", "time_filter": "week", "enabled": True},
                    {"name": "personalfinance", "time_filter": "week", "enabled": True}
                ]
            }

    def _load_expert_flairs(self) -> List[str]:
        """Load expert flair patterns."""
        # Can be extended to load from config
        return ['cpa', 'tax pro', 'ea', 'enrolled agent', 'tax attorney', 'tax professional']

    @retry_with_backoff(max_retries=3)
    def _initialize_reddit(self) -> praw.Reddit:
        """
        Initialize Reddit API client.

        Returns:
            Configured PRAW Reddit instance
        """
        client_id = os.getenv('REDDIT_CLIENT_ID')
        client_secret = os.getenv('REDDIT_CLIENT_SECRET')
        user_agent = os.getenv('REDDIT_USER_AGENT', 'RedditScraperBot/1.0')

        if not client_id or not client_secret:
            raise ValueError("Reddit API credentials not found in environment")

        reddit = praw.Reddit(
            client_id=client_id,
            client_secret=client_secret,
            user_agent=user_agent
        )

        # Test connection
        try:
            reddit.user.me()
            logger.info("Reddit API connection successful")
        except Exception as e:
            logger.info(f"Reddit API connection successful (read-only mode): {e}")

        return reddit

    def _check_expert_flair(self, flair_text: Optional[str]) -> bool:
        """
        Check if flair indicates expert advice.

        Args:
            flair_text: Flair text to check

        Returns:
            True if expert flair detected
        """
        if not flair_text:
            return False

        flair_lower = str(flair_text).lower()
        return any(expert in flair_lower for expert in self.expert_flairs)

    def _format_post_data(
        self,
        post: praw.models.Submission,
        comments_data: List[Dict[str, Any]],
        has_expert_advice: bool,
        subreddit_name: str,
        batch_id: str
    ) -> Dict[str, Any]:
        """
        Format post data for Supabase insertion.

        Args:
            post: Reddit post object
            comments_data: List of comment dictionaries
            has_expert_advice: Whether post has expert advice
            subreddit_name: Name of subreddit
            batch_id: Batch identifier

        Returns:
            Formatted record dictionary
        """
        discussion_data = {
            "post_url": f"https://www.reddit.com{post.permalink}",
            "post_title": post.title,
            "post_body": post.selftext,
            "post_author": post.author.name if post.author else "[deleted]",
            "comments": comments_data
        }

        record = {
            "post_id": post.id,
            "source_identifier": subreddit_name,
            "discussion_data": discussion_data,
            "has_expert_advice": has_expert_advice,
            "post_author_name": post.author.name if post.author else "[deleted]",
            "post_created_date": datetime.fromtimestamp(
                post.created_utc,
                tz=timezone.utc
            ).isoformat(),
            "comments_count": post.num_comments,
            "post_upvotes": post.score,
            "batch_id": batch_id
        }

        return record

    @retry_with_backoff(max_retries=2, base_delay=2.0)
    def _scrape_post(self, post: praw.models.Submission) -> tuple[List[Dict], bool]:
        """
        Scrape comments from a single post.

        Args:
            post: Reddit post object

        Returns:
            Tuple of (comments_data, has_expert_advice)
        """
        try:
            # Expand all comments (limit=0 means no "more comments" objects)
            post.comments.replace_more(limit=0)

            comments_data = []
            has_expert_advice = False

            for comment in post.comments.list():
                try:
                    author_flair = comment.author_flair_text
                    is_expert = self._check_expert_flair(author_flair)

                    if is_expert:
                        has_expert_advice = True

                    comments_data.append({
                        "body": comment.body,
                        "author": comment.author.name if comment.author else "[deleted]",
                        "upvotes": comment.score,
                        "author_flair": str(author_flair) if author_flair else ""
                    })
                except Exception as e:
                    logger.warning(f"Failed to process comment: {e}")
                    continue

            return comments_data, has_expert_advice

        except Exception as e:
            logger.error(f"Failed to scrape post {post.id}: {e}")
            raise

    def scrape_subreddit(
        self,
        subreddit_name: str,
        time_filter: str = 'week',
        force_full_scrape: bool = False
    ) -> Dict[str, Any]:
        """
        Scrape posts from a subreddit with incremental updates.

        Args:
            subreddit_name: Name of subreddit to scrape
            time_filter: Time filter (day, week, month, year, all)
            force_full_scrape: Ignore last scrape date and scrape all

        Returns:
            Dictionary with scraping results
        """
        subreddit_name = sanitize_subreddit_name(subreddit_name)
        batch_id = generate_batch_id(subreddit_name)

        logger.info(f"Starting scrape of r/{subreddit_name} (filter: {time_filter}, batch: {batch_id})")

        # Get last scrape date for incremental updates
        last_scrape_date = None
        if not force_full_scrape:
            last_scrape_date = self.supabase.get_last_scrape_date(subreddit_name)

        # Get subreddit object
        try:
            subreddit = self.reddit.subreddit(subreddit_name)
            # Test if subreddit is accessible
            _ = subreddit.display_name
        except Exception as e:
            logger.error(f"Failed to access r/{subreddit_name}: {e}")
            return {
                'subreddit': subreddit_name,
                'status': 'failed',
                'error': str(e),
                'posts_collected': 0
            }

        all_records = []
        processed_post_ids: Set[str] = set()
        skipped_old_posts = 0
        skipped_no_comments = 0
        skipped_duplicates = 0

        # Search by keywords
        for keyword_idx, keyword in enumerate(self.keywords, 1):
            logger.info(f"  [{keyword_idx}/{len(self.keywords)}] Searching for '{keyword}'...")

            try:
                search_results = subreddit.search(
                    keyword,
                    sort='relevance',
                    time_filter=time_filter,
                    limit=self.post_limit_per_keyword
                )

                for post in search_results:
                    # Skip posts without comments
                    if post.num_comments == 0:
                        skipped_no_comments += 1
                        continue

                    # Skip duplicate posts
                    if post.id in processed_post_ids:
                        skipped_duplicates += 1
                        continue

                    # Skip posts older than last scrape (incremental update)
                    if last_scrape_date:
                        post_date = datetime.fromtimestamp(post.created_utc, tz=timezone.utc)
                        if post_date <= last_scrape_date:
                            skipped_old_posts += 1
                            continue

                    # Scrape post comments
                    try:
                        comments_data, has_expert_advice = self._scrape_post(post)

                        # Format and add record
                        record = self._format_post_data(
                            post,
                            comments_data,
                            has_expert_advice,
                            subreddit_name,
                            batch_id
                        )
                        all_records.append(record)
                        processed_post_ids.add(post.id)

                        if len(all_records) % 10 == 0:
                            logger.info(f"    Collected {len(all_records)} posts so far...")

                    except Exception as e:
                        logger.warning(f"    Failed to scrape post {post.id}: {e}")
                        continue

                # Small delay to respect rate limits
                time.sleep(0.5)

            except Exception as e:
                logger.error(f"  Error searching for '{keyword}': {e}")
                continue

        # Results summary
        result = {
            'subreddit': subreddit_name,
            'status': 'completed',
            'posts_collected': len(all_records),
            'posts_with_expert_advice': sum(1 for r in all_records if r['has_expert_advice']),
            'skipped_old_posts': skipped_old_posts,
            'skipped_no_comments': skipped_no_comments,
            'skipped_duplicates': skipped_duplicates,
            'batch_id': batch_id,
            'time_filter': time_filter,
            'last_scrape_date': last_scrape_date.isoformat() if last_scrape_date else None
        }

        # Insert records to database
        if all_records:
            logger.info(f"Inserting {len(all_records)} records to Supabase...")
            inserted, failed = self.supabase.insert_records_batch(all_records)
            result['inserted'] = inserted
            result['failed'] = failed
        else:
            logger.info("No new posts to insert")
            result['inserted'] = 0
            result['failed'] = 0

        logger.info(f"Completed scrape of r/{subreddit_name}: {result}")
        return result

    def scrape_multiple_subreddits(
        self,
        subreddit_names: Optional[List[str]] = None,
        time_filter: Optional[str] = None,
        force_full_scrape: bool = False
    ) -> Dict[str, Any]:
        """
        Scrape multiple subreddits.

        Args:
            subreddit_names: List of subreddit names (defaults to config)
            time_filter: Time filter override
            force_full_scrape: Force full scrape for all

        Returns:
            Dictionary with aggregated results
        """
        # Use configured subreddits if not specified
        if subreddit_names is None:
            subreddits = [
                s for s in self.subreddits_config.get('subreddits', [])
                if s.get('enabled', True)
            ]
        else:
            subreddits = [{'name': name, 'time_filter': time_filter or 'week'} for name in subreddit_names]

        if not subreddits:
            logger.warning("No subreddits to scrape")
            return {'status': 'no_subreddits', 'results': []}

        logger.info(f"Starting scrape of {len(subreddits)} subreddits")

        results = []
        total_posts = 0
        total_inserted = 0
        total_failed = 0

        for idx, sub_config in enumerate(subreddits, 1):
            subreddit_name = sub_config['name']
            sub_time_filter = time_filter or sub_config.get('time_filter', 'week')

            logger.info(f"\n[{idx}/{len(subreddits)}] Scraping r/{subreddit_name}...")

            try:
                result = self.scrape_subreddit(
                    subreddit_name,
                    time_filter=sub_time_filter,
                    force_full_scrape=force_full_scrape
                )
                results.append(result)

                total_posts += result.get('posts_collected', 0)
                total_inserted += result.get('inserted', 0)
                total_failed += result.get('failed', 0)

            except Exception as e:
                logger.error(f"Failed to scrape r/{subreddit_name}: {e}")
                results.append({
                    'subreddit': subreddit_name,
                    'status': 'failed',
                    'error': str(e)
                })

        summary = {
            'status': 'completed',
            'subreddits_scraped': len(subreddits),
            'total_posts_collected': total_posts,
            'total_inserted': total_inserted,
            'total_failed': total_failed,
            'results': results
        }

        logger.info(f"\n=== Scraping Summary ===")
        logger.info(f"Subreddits: {len(subreddits)}")
        logger.info(f"Posts collected: {total_posts}")
        logger.info(f"Inserted: {total_inserted}")
        logger.info(f"Failed: {total_failed}")

        return summary
