"""
Supabase client module with batch processing and incremental updates.
"""

import os
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone
from supabase import create_client, Client

from app.logger import setup_logger
from app.utils import retry_with_backoff, chunk_list, estimate_json_size_kb

logger = setup_logger(__name__)


class SupabaseClient:
    """Wrapper for Supabase operations with batch processing."""

    def __init__(self, url: Optional[str] = None, key: Optional[str] = None):
        """
        Initialize Supabase client.

        Args:
            url: Supabase project URL (defaults to env var)
            key: Supabase API key (defaults to env var)
        """
        self.url = url or os.getenv('SUPABASE_URL')
        self.key = key or os.getenv('SUPABASE_KEY')

        if not self.url or not self.key:
            raise ValueError("Supabase URL and KEY must be provided or set in environment")

        self.client: Client = create_client(self.url, self.key)
        self.table_name = os.getenv('SUPABASE_TABLE', 'reddit_discussions')
        self.batch_size = int(os.getenv('SUPABASE_BATCH_SIZE', '25'))

        logger.info(f"Initialized Supabase client (table: {self.table_name}, batch_size: {self.batch_size})")

    @retry_with_backoff(max_retries=3)
    def test_connection(self) -> bool:
        """
        Test Supabase connection.

        Returns:
            True if connection successful
        """
        try:
            # Try to fetch one record to test connection
            self.client.table(self.table_name).select("post_id").limit(1).execute()
            logger.info("Supabase connection test successful")
            return True
        except Exception as e:
            logger.error(f"Supabase connection test failed: {e}")
            raise

    def get_last_scrape_date(self, subreddit: str) -> Optional[datetime]:
        """
        Get the date of the last scrape for a specific subreddit.

        Args:
            subreddit: Name of the subreddit

        Returns:
            Datetime of last scrape or None if no previous scrapes
        """
        try:
            result = self.client.table(self.table_name) \
                .select("post_created_date") \
                .eq("source_identifier", subreddit) \
                .order("post_created_date", desc=True) \
                .limit(1) \
                .execute()

            if result.data and len(result.data) > 0:
                last_date_str = result.data[0]['post_created_date']
                last_date = datetime.fromisoformat(last_date_str.replace('Z', '+00:00'))
                logger.info(f"Last scrape date for r/{subreddit}: {last_date.isoformat()}")
                return last_date
            else:
                logger.info(f"No previous scrapes found for r/{subreddit}")
                return None

        except Exception as e:
            logger.error(f"Failed to get last scrape date for r/{subreddit}: {e}")
            return None

    def post_exists(self, post_id: str) -> bool:
        """
        Check if a post already exists in database.

        Args:
            post_id: Reddit post ID

        Returns:
            True if post exists
        """
        try:
            result = self.client.table(self.table_name) \
                .select("post_id") \
                .eq("post_id", post_id) \
                .limit(1) \
                .execute()

            return len(result.data) > 0

        except Exception as e:
            logger.error(f"Failed to check if post exists (post_id: {post_id}): {e}")
            return False

    def get_existing_post_ids(self, post_ids: List[str]) -> set:
        """
        Get list of post IDs that already exist in database.

        Args:
            post_ids: List of post IDs to check

        Returns:
            Set of existing post IDs
        """
        try:
            # Supabase has a limit on the number of items in 'in' filter
            # Process in chunks of 100
            existing_ids = set()

            for chunk in chunk_list(post_ids, 100):
                result = self.client.table(self.table_name) \
                    .select("post_id") \
                    .in_("post_id", chunk) \
                    .execute()

                existing_ids.update(row['post_id'] for row in result.data)

            logger.info(f"Found {len(existing_ids)} existing posts out of {len(post_ids)} checked")
            return existing_ids

        except Exception as e:
            logger.error(f"Failed to get existing post IDs: {e}")
            return set()

    @retry_with_backoff(max_retries=3, base_delay=2.0)
    def insert_batch(self, records: List[Dict[str, Any]]) -> tuple[bool, int]:
        """
        Insert batch of records with retry logic.

        Args:
            records: List of records to insert

        Returns:
            Tuple of (success, count_inserted)
        """
        try:
            # Use upsert to handle duplicates gracefully
            result = self.client.table(self.table_name) \
                .upsert(records, on_conflict='post_id') \
                .execute()

            count = len(result.data)
            logger.info(f"Successfully inserted/updated {count} records")
            return True, count

        except Exception as e:
            logger.error(f"Failed to insert batch of {len(records)} records: {e}")
            raise

    def insert_records_batch(self, records: List[Dict[str, Any]]) -> tuple[int, int]:
        """
        Insert records in batches with progress tracking.

        Args:
            records: List of all records to insert

        Returns:
            Tuple of (total_inserted, total_failed)
        """
        if not records:
            logger.warning("No records to insert")
            return 0, 0

        total_inserted = 0
        total_failed = 0
        total_batches = (len(records) + self.batch_size - 1) // self.batch_size

        logger.info(f"Starting batch insert of {len(records)} records in {total_batches} batches (batch_size: {self.batch_size})")

        # Calculate average record size for logging
        if records:
            avg_size = estimate_json_size_kb(records[0])
            logger.info(f"Average record size: ~{avg_size:.2f} KB")

        for batch_num, batch in enumerate(chunk_list(records, self.batch_size), 1):
            try:
                success, count = self.insert_batch(batch)
                if success:
                    total_inserted += count
                    logger.info(
                        f"Batch {batch_num}/{total_batches} completed: "
                        f"{count} records inserted "
                        f"(Total: {total_inserted}/{len(records)})"
                    )
                else:
                    total_failed += len(batch)
                    logger.error(f"Batch {batch_num}/{total_batches} failed")

            except Exception as e:
                total_failed += len(batch)
                logger.error(f"Batch {batch_num}/{total_batches} failed with error: {e}")

        logger.info(f"Batch insert completed: {total_inserted} inserted, {total_failed} failed")
        return total_inserted, total_failed

    def get_subreddit_statistics(self, subreddit: str) -> Dict[str, Any]:
        """
        Get statistics for a subreddit.

        Args:
            subreddit: Name of the subreddit

        Returns:
            Dictionary with statistics
        """
        try:
            # Get total count
            count_result = self.client.table(self.table_name) \
                .select("*", count='exact') \
                .eq("source_identifier", subreddit) \
                .execute()

            total_posts = count_result.count if hasattr(count_result, 'count') else 0

            # Get posts with expert advice
            expert_result = self.client.table(self.table_name) \
                .select("*", count='exact') \
                .eq("source_identifier", subreddit) \
                .eq("has_expert_advice", True) \
                .execute()

            expert_posts = expert_result.count if hasattr(expert_result, 'count') else 0

            # Get date range
            date_result = self.client.table(self.table_name) \
                .select("post_created_date") \
                .eq("source_identifier", subreddit) \
                .order("post_created_date", desc=False) \
                .limit(1) \
                .execute()

            oldest_post = None
            if date_result.data and len(date_result.data) > 0:
                oldest_post = date_result.data[0]['post_created_date']

            newest_post_result = self.client.table(self.table_name) \
                .select("post_created_date") \
                .eq("source_identifier", subreddit) \
                .order("post_created_date", desc=True) \
                .limit(1) \
                .execute()

            newest_post = None
            if newest_post_result.data and len(newest_post_result.data) > 0:
                newest_post = newest_post_result.data[0]['post_created_date']

            stats = {
                'subreddit': subreddit,
                'total_posts': total_posts,
                'expert_posts': expert_posts,
                'expert_percentage': round((expert_posts / total_posts * 100) if total_posts > 0 else 0, 2),
                'oldest_post_date': oldest_post,
                'newest_post_date': newest_post
            }

            logger.info(f"Statistics for r/{subreddit}: {stats}")
            return stats

        except Exception as e:
            logger.error(f"Failed to get statistics for r/{subreddit}: {e}")
            return {
                'subreddit': subreddit,
                'error': str(e)
            }

    def delete_batch(self, batch_id: str) -> bool:
        """
        Delete all records from a specific batch.

        Args:
            batch_id: Batch ID to delete

        Returns:
            True if successful
        """
        try:
            result = self.client.table(self.table_name) \
                .delete() \
                .eq("batch_id", batch_id) \
                .execute()

            logger.info(f"Deleted batch: {batch_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to delete batch {batch_id}: {e}")
            return False
