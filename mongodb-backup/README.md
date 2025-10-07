# MongoDB Backup Solution

A Kubernetes-native MongoDB backup solution using `mongodump` with automated S3 uploads.

## Overview

This solution provides automated MongoDB backups with the following features:

- **Hourly backups** for small databases (< 120MB)
- **Daily backups** for large databases (> 1GB)
- **Per-database backup files** for granular restore capability
- **Automatic S3 upload** with date-based organization
- **Pre-flight connection testing** via init containers
- **Configurable via environment variables**

## Architecture

```
┌─────────────────────────────────────────┐
│  CronJob Triggers (Hourly/Daily)       │
└─────────────────────────────────────────┘
              ↓
┌─────────────────────────────────────────┐
│  Init Container: test-connections       │
│  • Validates MongoDB connectivity       │
│  • Validates S3 access                  │
│  • Fails fast if issues detected        │
└─────────────────────────────────────────┘
              ↓ (only if tests pass)
┌─────────────────────────────────────────┐
│  Main Container: mongodb-backup         │
│  • Runs mongodump per database          │
│  • Compresses with gzip                 │
│  • Uploads to S3 with timestamp         │
│  • Reports backup status                │
└─────────────────────────────────────────┘
```

## S3 Backup Structure

```
s3://backup-bucket/
└── mongodump/
    ├── 20251007/
    │   ├── admin-20251007-010000.gz
    │   ├── config-20251007-010000.gz
    │   ├── payment-20251007-010000.gz
    │   └── data-20251007-020000.gz
    ├── 20251008/
    │   └── ...
    └── 20251009/
        └── ...
```

## Prerequisites

### Required Kubernetes Resources

1. **MongoDB Instance**
   - Running in Kubernetes
   - Accessible from backup pods
   - Credentials stored in a Kubernetes secret

2. **S3-Compatible Storage**
   - AWS S3, MinIO, or compatible service
   - Credentials with read/write access
   - Existing bucket created

3. **Kubernetes Secrets**

   **MongoDB credentials:**
   ```bash
   kubectl create secret generic mongodb-auth \
     --from-literal=mongodb-root-password='your-password' \
     -n mongodb
   ```

   **S3 credentials:**
   ```bash
   kubectl create secret generic mongodb-s3-credentials \
     --from-literal=cloud='[default]
   aws_access_key_id=YOUR_ACCESS_KEY
   aws_secret_access_key=YOUR_SECRET_KEY' \
     -n mongodb-backup
   ```

## Deployment Methods

### Method 1: Deploy with kubectl (Recommended)

1. **Clone or download this repository**

2. **Review and customize configuration**

   Edit `cronjob-hourly.yaml` and `cronjob-daily.yaml` to adjust:
   - Database lists (`DBS_TO_BACKUP`)
   - S3 bucket name (`S3_BUCKET`)
   - S3 endpoint (`S3_ENDPOINT`)
   - MongoDB host (`MONGODB_HOST`)
   - Backup schedules
   - Resource limits

3. **Apply the manifests**

   ```bash
   # Apply all resources
   kubectl apply -f mongodb-backup/

   # Or apply individually
   kubectl apply -f mongodb-backup/rbac.yaml
   kubectl apply -f mongodb-backup/configmap.yaml
   kubectl apply -f mongodb-backup/cronjob-hourly.yaml
   kubectl apply -f mongodb-backup/cronjob-daily.yaml
   ```

4. **Verify deployment**

   ```bash
   # Check CronJobs
   kubectl get cronjob -n mongodb-backup

   # Check ServiceAccount and RBAC
   kubectl get sa mongodb-backup -n mongodb-backup
   kubectl get role mongodb-backup-secret-reader -n mongodb
   ```

### Method 2: Deploy with Kustomize

1. **The directory already contains a `kustomization.yaml`**

2. **Deploy using kubectl with kustomize**

   ```bash
   kubectl apply -k mongodb-backup/
   ```

3. **Or use kustomize directly**

   ```bash
   kustomize build mongodb-backup/ | kubectl apply -f -
   ```

### Method 3: Deploy with Helm Chart

**Note:** This directory doesn't include a Helm chart, but you can create one:

1. **Create Helm chart structure**

   ```bash
   helm create mongodb-backup-chart
   cd mongodb-backup-chart
   rm -rf templates/*
   ```

2. **Copy manifests to templates**

   ```bash
   cp ../mongodb-backup/*.yaml templates/
   rm templates/kustomization.yaml
   ```

3. **Create `values.yaml`**

   ```yaml
   # values.yaml
   namespace: mongodb-backup
   
   mongodb:
     host: mongodb-0.mongodb-headless.mongodb.svc.cluster.local
     port: 27017
     replicaSet: rs0
     authDatabase: admin
     user: root
     secretName: mongodb-auth
     secretKey: mongodb-root-password
   
   s3:
     endpoint: https://s3.cloud.aws
     bucket: backup-production-mongodb
     prefix: mongodump
     secretName: mongodb-backup-secrets
     secretKey: s3-bckup
   
   backup:
     hourly:
       schedule: "0 * * * *"
       databases: "admin,config,management,security,userprofile"
       resources:
         requests:
           memory: 256Mi
           cpu: 100m
         limits:
           memory: 512Mi
           cpu: 500m
     
     daily:
       schedule: "0 2 * * *"
       databases: "data,stats"
       resources:
         requests:
           memory: 1Gi
           cpu: 500m
         limits:
           memory: 2Gi
           cpu: 1000m
   
   nodeSelector:
     node: app
   
   tolerations:
     - key: node
       value: app
       operator: Equal
       effect: NoSchedule
   ```

4. **Parameterize templates**

   Replace hardcoded values in YAML files with:
   ```yaml
   {{ .Values.mongodb.host }}
   {{ .Values.s3.bucket }}
   {{ .Values.backup.hourly.schedule }}
   ```

5. **Install with Helm**

   ```bash
   helm install mongodb-backup ./mongodb-backup-chart \
     --namespace mongodb-backup \
     --values values.yaml
   ```

6. **Upgrade with Helm**

   ```bash
   helm upgrade mongodb-backup ./mongodb-backup-chart \
     --namespace mongodb-backup \
     --values values.yaml
   ```

## Configuration

### Environment Variables

All configuration is done via environment variables in the CronJob manifests:

| Variable | Description | Example |
|----------|-------------|---------|
| `BACKUP_TYPE` | Backup frequency identifier | `hourly`, `daily` |
| `DBS_TO_BACKUP` | Comma-separated database list | `admin,config,payment` |
| `S3_ENDPOINT` | S3 service endpoint URL | `https://s3.amazonaws.com` |
| `S3_BUCKET` | S3 bucket name | `mongodb-backups` |
| `S3_PREFIX` | S3 path prefix | `mongodump` |
| `MONGODB_HOST` | MongoDB host address | `mongodb-0.mongodb.svc.cluster.local` |
| `MONGODB_PORT` | MongoDB port | `27017` |
| `MONGODB_REPLICA_SET` | Replica set name | `rs0` |
| `MONGODB_AUTH_DB` | Authentication database | `admin` |
| `MONGODB_USER` | MongoDB username | `root` |
| `MONGODB_PASSWORD` | MongoDB password (from secret) | - |

### Backup Schedules

Modify the `schedule` field in CronJob specs:

```yaml
spec:
  schedule: "0 * * * *"  # Cron format: minute hour day month weekday
```

Common schedules:
- `"0 * * * *"` - Every hour at minute 0
- `"0 2 * * *"` - Every day at 2:00 AM
- `"0 0 * * 0"` - Every Sunday at midnight
- `"*/30 * * * *"` - Every 30 minutes

### Resource Limits

Adjust based on your database sizes:

```yaml
resources:
  requests:
    memory: "256Mi"    # Minimum required
    cpu: "100m"        # Minimum required
  limits:
    memory: "512Mi"    # Maximum allowed
    cpu: "500m"        # Maximum allowed
```

## Testing

### Manual Test Run

Test backups without waiting for the schedule:

```bash
# Create a test job from the hourly CronJob
kubectl create job --from=cronjob/mongodb-backup-hourly \
  mongodb-backup-test-$(date +%s) \
  -n mongodb-backup

# Watch the job
kubectl get jobs -n mongodb-backup -w

# View logs
kubectl logs -f job/mongodb-backup-test-XXXXX -n mongodb-backup

# Check both containers
kubectl logs job/mongodb-backup-test-XXXXX -n mongodb-backup -c test-connections
kubectl logs job/mongodb-backup-test-XXXXX -n mongodb-backup -c mongodb-backup
```

### Verify S3 Upload

```bash
# List backups in S3
aws s3 ls s3://your-bucket/mongodump/ --recursive

# Expected output:
# 2025-10-07/admin-20251007-140000.gz
# 2025-10-07/config-20251007-140000.gz
# ...
```

### Test Restore

```bash
# Download a backup
aws s3 cp s3://your-bucket/mongodump/20251007/admin-20251007-140000.gz .

# Restore to MongoDB
mongorestore \
  --host mongodb-0.mongodb.svc.cluster.local \
  --port 27017 \
  --username root \
  --password 'your-password' \
  --authenticationDatabase admin \
  --gzip \
  --archive=admin-20251007-140000.gz
```

## Monitoring

### Check CronJob Status

```bash
# List all backup CronJobs
kubectl get cronjob -n mongodb-backup | grep mongodb-backup

# View CronJob details
kubectl describe cronjob mongodb-backup-hourly -n mongodb-backup

# View recent jobs
kubectl get jobs -n mongodb-backup --sort-by=.metadata.creationTimestamp
```

### View Logs

```bash
# Get recent job name
JOB_NAME=$(kubectl get jobs -n mongodb-backup -l app=mongodb-backup --sort-by=.metadata.creationTimestamp | tail -1 | awk '{print $1}')

# View init container logs (connection tests)
kubectl logs -n mongodb-backup job/$JOB_NAME -c test-connections

# View main container logs (backup execution)
kubectl logs -n mongodb-backup job/$JOB_NAME -c mongodb-backup

# Follow logs in real-time
kubectl logs -n mongodb-backup job/$JOB_NAME -c mongodb-backup -f
```

### Job History

```bash
# View successful jobs
kubectl get jobs -n mongodb-backup -l app=mongodb-backup

# View failed jobs
kubectl get jobs -n mongodb-backup -l app=mongodb-backup --field-selector status.successful=0

# Delete old completed jobs
kubectl delete jobs -n mongodb-backup -l app=mongodb-backup --field-selector status.successful=1
```

## Troubleshooting

### Common Issues

#### 1. MongoDB Connection Failed

**Symptoms:** Init container fails with "Failed to connect to MongoDB"

**Solutions:**
- Verify MongoDB is running: `kubectl get pods -n mongodb`
- Check MONGODB_HOST is correct
- Verify mongodb-auth secret exists: `kubectl get secret mongodb-auth -n mongodb`
- Test connectivity: 
  ```bash
  kubectl run -it --rm debug --image=mongo:7.0 --restart=Never -- \
    mongosh "mongodb://root:password@mongodb-0.mongodb.svc.cluster.local:27017/admin"
  ```

#### 2. S3 Upload Failed

**Symptoms:** Backup succeeds but upload fails

**Solutions:**
- Verify S3 credentials: `kubectl get secret mongodb-backup-secrets -n mongodb-backup`
- Check S3 endpoint is accessible
- Verify bucket exists
- Test S3 access:
  ```bash
  kubectl run -it --rm aws-test --image=amazon/aws-cli --restart=Never -- \
    s3 ls s3://your-bucket/ --endpoint-url=https://your-endpoint
  ```

#### 3. Permission Denied (RBAC)

**Symptoms:** Cannot read mongodb-auth secret

**Solutions:**
- Verify RBAC resources exist:
  ```bash
  kubectl get sa mongodb-backup -n mongodb-backup
  kubectl get role mongodb-backup-secret-reader -n mongodb
  kubectl get rolebinding mongodb-backup-secret-reader -n mongodb
  ```
- Check RoleBinding:
  ```bash
  kubectl describe rolebinding mongodb-backup-secret-reader -n mongodb
  ```

#### 4. Out of Memory

**Symptoms:** Pod OOMKilled during backup

**Solutions:**
- Increase memory limits in CronJob
- Reduce number of databases per job
- Split large databases into separate CronJobs

#### 5. Init Container Stuck

**Symptoms:** Init container runs but never completes

**Solutions:**
- Check init container logs: `kubectl logs <pod> -n mongodb-backup -c test-connections`
- Verify network policies allow egress
- Check DNS resolution works in pod

## Retention and Cleanup

**Note:** This solution does NOT include automatic cleanup of old backups.
## Contributing

Improvements and suggestions are welcome:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## License

[Your License Here]

## Support

For issues and questions:
- Create an issue in the repository
- Contact: [Your Contact Info]

## Changelog

### v1.0.0 (2025-10-07)
- Initial release
- Hourly and daily backup schedules
- Init container for connection testing
- Environment variable based configuration
- S3 upload with date-based organization
