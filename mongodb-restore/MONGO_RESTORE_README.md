# MongoDB Restore Manager

A Python script to restore MongoDB databases and collections from S3 or local backups into Kubernetes clusters.

## Features

- ✅ Restore full database or specific collections
- ✅ Rename databases and collections during restore
- ✅ S3 support with custom endpoints (AWS, OVH, MinIO)
- ✅ MongoDB authentication support
- ✅ Automatic format detection (`.gz`, `.tar.gz`, archive)
- ✅ Overwrite protection with confirmation prompts
- ✅ Auto-connects to Kubernetes using current context

## Quick Start

### Requirements
```bash
# Verify prerequisites
kubectl get pods -n mongodb
aws --version
python3 --version
```

### Basic Usage

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n <namespace> \
  -d <target-database> \
  --s3 s3://bucket/backup.gz \
  --mongo-user <user> \
  --mongo-password '<password>'
```

## Command Examples

### 1. Restore Full Database (New Name)

Restore `payment` database from backup as `payment-restored`:

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  --source-db payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo'
```

**Result:** Restores all 8 collections (10,217+ documents)

---

### 2. Restore Specific Collection

Restore only `user_payments` collection:

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  -c user_payments \
  --source-db payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo'
```

**Result:** Restores 10,217 documents in `user_payments` collection only

---

### 3. Restore Collection with New Name

Restore `user_payments` as `user_payments_backup`:

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  -c user_payments_backup \
  --source-db payment \
  --source-collection user_payments \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo'
```

**Result:** Creates new collection `user_payments_backup` with 10,217 documents

---

### 4. Overwrite Existing Database

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  --source-db payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo'
```

**Prompt:** `Database 'payment-restored' already exists! Do you want to overwrite it? (yes/no):`

---

### 5. Restore Same Database (In-Place)

⚠️ **WARNING:** Overwrites production data!

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo'
```

---

### 6. Restore from Local File

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  --backup /path/to/local/payment-20251009-090448.gz \
  --mongo-user root \
  --mongo-password 'mongo'
```

---

### 7. Without Authentication

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  --source-db payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net
```

---

### 8. Skip Confirmation (Automation)

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  --source-db payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo' \
  --skip-confirm
```

---

### 9. Dry Run (Test Mode)

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb \
  -d payment-restored \
  --source-db payment \
  --s3 s3://backup-production-mongodb/mongodump/20251009/payment-20251009-090448.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root \
  --mongo-password 'mongo' \
  --dry-run
```

---

## S3 Provider Examples

### OVH Cloud

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d my-database \
  --s3 s3://backup-production-mongodb/mongodump/20251009/backup.gz \
  --profile velero-ovh \
  --endpoint-url https://s3.gra.perf.cloud.ovh.net \
  --mongo-user root --mongo-password 'password'
```

### AWS S3

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d my-database \
  --s3 s3://my-backup-bucket/backups/backup.gz \
  --profile default \
  --mongo-user root --mongo-password 'password'
```

### MinIO

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d my-database \
  --s3 s3://my-bucket/backup.gz \
  --endpoint-url https://minio.example.com \
  --profile minio \
  --mongo-user root --mongo-password 'password'
```

### Local Backup File

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d my-database \
  --backup /path/to/local/backup.gz \
  --mongo-user root --mongo-password 'password'
```

---

## Common Use Cases

### Backup Collection Before Update

```bash
# Create backup copy with timestamp
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d production \
  -c users_backup_20251009 \
  --source-db production --source-collection users \
  --s3 s3://backups/production.gz \
  --mongo-user root --mongo-password 'pass'
```

### Create Test Environment

```bash
# Copy production data to test database
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d test \
  --source-db production \
  --s3 s3://backups/production-latest.gz \
  --mongo-user root --mongo-password 'pass'
```

### Restore Specific Collection from Different Backup

```bash
python3 scripts/k8s_mongodb_restore.py \
  -n mongodb -d my-database \
  -c products --source-db old-database \
  --s3 s3://backups/old-backup.gz \
  --mongo-user root --mongo-password 'pass'
```

---

## Arguments Reference

### Required

| Argument | Description |
|----------|-------------|
| `-n`, `--namespace` | Kubernetes namespace where MongoDB runs |
| `-d`, `--database` | Target database name |
| `--s3` or `--backup` | S3 path or local file path |

### Optional

| Argument | Description | Default |
|----------|-------------|---------|
| `-c`, `--collection` | Specific collection to restore | Full DB |
| `--source-db` | Source database name in backup | Same as `-d` |
| `--source-collection` | Source collection name in backup | Same as `-c` |
| `--profile` | AWS profile for S3 | Default |
| `--endpoint-url` | Custom S3 endpoint | AWS |
| `--mongo-user` | MongoDB username | None |
| `--mongo-password` | MongoDB password | None |
| `--mongo-auth-db` | Auth database | `admin` |
| `--mongo-pod` | Specific pod name | Auto-detect |
| `--skip-confirm` | Skip confirmation prompts | False |
| `--dry-run` | Test without restoring | False |

---

## MongoDB Commands

### Interactive Shell

```bash
kubectl exec -it -n mongodb mongodb-0 -- mongosh -u root -p 'mongo' --authenticationDatabase admin
```

**Inside shell:**
```javascript
show dbs                              // List databases
use payment-restored                  // Switch database
show collections                      // List collections
db.user_payments.countDocuments()     // Count documents
db.user_payments.findOne()            // View sample
exit                                  // Exit
```

### Quick One-Liners

**List all databases:**
```bash
kubectl exec -n mongodb mongodb-0 -- mongosh -u root -p 'mongo' --authenticationDatabase admin --quiet --eval 'db.adminCommand("listDatabases").databases.map(d => d.name)'
```

**List collections:**
```bash
kubectl exec -n mongodb mongodb-0 -- mongosh -u root -p 'mongo' --authenticationDatabase admin payment-restored --quiet --eval 'db.getCollectionNames()'
```

**Count documents:**
```bash
kubectl exec -n mongodb mongodb-0 -- mongosh -u root -p 'mongo' --authenticationDatabase admin payment-restored --quiet --eval 'db.user_payments.countDocuments()'
```

**Collection stats:**
```bash
kubectl exec -n mongodb mongodb-0 -- mongosh -u root -p 'mongo' --authenticationDatabase admin payment-restored --quiet --eval 'db.getCollectionNames().forEach(function(col) { print(col + ": " + db[col].countDocuments() + " documents") })'
```

---

## Troubleshooting

### Issue: "No MongoDB pod found"

```bash
# Check pod exists
kubectl get pods -n mongodb -l app=mongodb

# Or specify pod name directly
--mongo-pod mongodb-0
```

### Issue: "Authentication failed"

```bash
# Verify credentials
kubectl exec -n mongodb mongodb-0 -- mongosh -u root -p 'your-password' --authenticationDatabase admin --quiet --eval 'db.version()'

# Use plain text password (not base64)
--mongo-password 'plain-text-password'
```

### Issue: "Unauthorized to execute command"

System collections (`system.users`, `system.version`) can only be restored to `admin` database:

```bash
# Restore admin to admin (not to another database)
-d admin --s3 s3://bucket/admin-backup.gz
```

### Issue: Slow restore

**Typical times:**
- Download (43 MB): ~20 seconds
- Copy to pod (257 MB): ~2-3 minutes
- Restore (10K docs): ~10-15 seconds
- **Total: ~4 minutes**

---

## Security Best Practices

### Password Handling

**Option 1: Environment variable**
```bash
export MONGO_PASSWORD='your-password'
python3 scripts/k8s_mongodb_restore.py ... --mongo-password "$MONGO_PASSWORD"
```

**Option 2: From Kubernetes secret**
```bash
MONGO_PASSWORD=$(kubectl get secret mongodb-secret -n mongodb -o jsonpath='{.data.password}' | base64 -d)
python3 scripts/k8s_mongodb_restore.py ... --mongo-password "$MONGO_PASSWORD"
```

### S3 Credentials

```bash
# Configure AWS profile
aws configure --profile velero-ovh

# Use in script
--profile velero-ovh
```

---

## Performance

Based on real-world usage with OVH S3:

| Operation | Size | Time |
|-----------|------|------|
| S3 Download | 43 MB | ~20s |
| Copy to Pod | 257 MB | ~3min |
| Database Restore | 8 collections | ~15s |
| Collection Restore | 10,217 docs | ~13s |
| **Total (Full DB)** | **257 MB** | **~4min** |

---

## FAQ

**Q: Can I restore multiple collections at once?**  
A: Run the script multiple times with different `-c` values.

**Q: Can I restore to a different MongoDB version?**  
A: Usually yes, but test first. MongoDB 6.x can typically restore from 5.x backups.

**Q: What backup formats are supported?**  
A: `.gz` (archive), `.tar.gz`, `.tgz`, and directory-based dumps.

**Q: Can I schedule automated restores?**  
A: Yes! Use `--skip-confirm` in a Kubernetes CronJob or CI/CD pipeline.

**Q: Does this work with MongoDB Atlas?**  
A: No, this is for self-hosted MongoDB in Kubernetes only.

---

## Complete Example Output

```
[15:36:29] [INFO] ======================================================================
[15:36:29] [INFO] MongoDB Restore Manager
[15:36:29] [INFO] ======================================================================
[15:36:29] [INFO] Validating kubectl context...
[15:36:29] [SUCCESS] Using kubectl context: staging
[15:36:30] [SUCCESS] Namespace 'mongodb' is active
[15:36:30] [SUCCESS] Found MongoDB pod: mongodb-0
[15:36:36] [SUCCESS] MongoDB connection successful (version: 6.0.9)
[15:36:36] [INFO] Authenticated as user: root
[15:36:54] [SUCCESS] Downloaded backup file (43.32 MB)
[15:36:55] [INFO] Not a tar archive - detected mongodump --archive format
[15:39:20] [SUCCESS] Backup copied to pod
[15:39:25] [WARNING] Database 'payment-restored' already exists!
Do you want to overwrite it? (yes/no): yes
[15:39:52] [SUCCESS] Database 'payment-restored' restored successfully
[15:40:01] [SUCCESS] Database 'payment-restored' collections: [
  'ip_vats',
  'star_member_plans',
  'user_payments',
  'user_subscription_events',
  'user_vats',
  'user_subscriptions',
  'products',
  'products_20250403'
]
[15:40:03] [SUCCESS] Restore completed successfully!
```

---

**Script location:** `scripts/k8s_mongodb_restore.py`  
**Version:** 1.0  
**Last updated:** 2025-01-09
