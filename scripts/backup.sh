#!/bin/bash

# backup.sh - Automated backup script for DocMind AI
# Run daily via cron: 0 3 * * * /home/ubuntu/scripts/backup.sh

set -e

BACKUP_DIR="/home/ubuntu/backups"
DATE=$(date +%Y%m%d-%H%M%S)
LOG_FILE="/home/ubuntu/backup.log"

mkdir -p $BACKUP_DIR

echo "[$(date)] Starting backup..." | tee -a $LOG_FILE

# Backup backend data volume (includes SQLite DB and ChromaDB)
echo "Backing up backend data..." | tee -a $LOG_FILE
docker run --rm \
  -v backend-data:/data \
  -v $BACKUP_DIR:/backup \
  ubuntu tar czf /backup/backend-$DATE.tar.gz /data 2>&1 | tee -a $LOG_FILE

BACKUP_SIZE=$(du -h $BACKUP_DIR/backend-$DATE.tar.gz | cut -f1)
echo "Backup created: backend-$DATE.tar.gz (Size: $BACKUP_SIZE)" | tee -a $LOG_FILE

# Keep only last 7 days of backups
echo "Cleaning old backups (keeping last 7 days)..." | tee -a $LOG_FILE
find $BACKUP_DIR -name "backend-*.tar.gz" -mtime +7 -delete 2>&1 | tee -a $LOG_FILE

# Count remaining backups
BACKUP_COUNT=$(ls -1 $BACKUP_DIR/backend-*.tar.gz 2>/dev/null | wc -l)
echo "Total backups: $BACKUP_COUNT" | tee -a $LOG_FILE

# Optional: Upload to S3 (uncomment if S3 bucket is configured)
# S3_BUCKET="s3://docmind-backups-20261206"
# echo "Uploading to S3..." | tee -a $LOG_FILE
# aws s3 cp $BACKUP_DIR/backend-$DATE.tar.gz $S3_BUCKET/ 2>&1 | tee -a $LOG_FILE

# Disk space check
DISK_USAGE=$(df -h / | awk 'NR==2 {print $5}')
echo "Current disk usage: $DISK_USAGE" | tee -a $LOG_FILE

echo "[$(date)] Backup completed successfully!" | tee -a $LOG_FILE
echo "---" | tee -a $LOG_FILE

# Keep only last 100 lines of log
tail -n 100 $LOG_FILE > ${LOG_FILE}.tmp && mv ${LOG_FILE}.tmp $LOG_FILE

exit 0
