#!/bin/bash

# health-check.sh - Monitor DocMind AI services
# Run this on EC2 instance via cron every 5 minutes

LOG_FILE="/home/ubuntu/health-check.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

echo "[$TIMESTAMP] Running health check..." >> $LOG_FILE

# Check if containers are running
BACKEND_STATUS=$(docker inspect -f '{{.State.Running}}' docmind-backend 2>/dev/null || echo "false")
FRONTEND_STATUS=$(docker inspect -f '{{.State.Running}}' docmind-frontend 2>/dev/null || echo "false")

echo "Backend running: $BACKEND_STATUS" >> $LOG_FILE
echo "Frontend running: $FRONTEND_STATUS" >> $LOG_FILE

# Check HTTP endpoints
BACKEND_HTTP=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8080/docs 2>/dev/null || echo "000")
FRONTEND_HTTP=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:3000 2>/dev/null || echo "000")

echo "Backend HTTP: $BACKEND_HTTP" >> $LOG_FILE
echo "Frontend HTTP: $FRONTEND_HTTP" >> $LOG_FILE

# Restart if down
if [ "$BACKEND_STATUS" = "false" ]; then
    echo "⚠️ Backend is down! Attempting restart..." >> $LOG_FILE
    docker start docmind-backend >> $LOG_FILE 2>&1
    echo "Backend restart attempted" >> $LOG_FILE
fi

if [ "$FRONTEND_STATUS" = "false" ]; then
    echo "⚠️ Frontend is down! Attempting restart..." >> $LOG_FILE
    docker start docmind-frontend >> $LOG_FILE 2>&1
    echo "Frontend restart attempted" >> $LOG_FILE
fi

# Check disk space (alert if > 80%)
DISK_USAGE=$(df -h / | awk 'NR==2 {print $5}' | sed 's/%//')
echo "Disk usage: ${DISK_USAGE}%" >> $LOG_FILE

if [ "$DISK_USAGE" -gt 80 ]; then
    echo "⚠️ WARNING: Disk usage is high (${DISK_USAGE}%)" >> $LOG_FILE
fi

# Check memory usage
MEMORY_USAGE=$(free | grep Mem | awk '{printf "%.0f", $3/$2 * 100}')
echo "Memory usage: ${MEMORY_USAGE}%" >> $LOG_FILE

if [ "$MEMORY_USAGE" -gt 90 ]; then
    echo "⚠️ WARNING: Memory usage is high (${MEMORY_USAGE}%)" >> $LOG_FILE
fi

echo "---" >> $LOG_FILE

# Keep only last 1000 lines of log
tail -n 1000 $LOG_FILE > ${LOG_FILE}.tmp && mv ${LOG_FILE}.tmp $LOG_FILE

exit 0
