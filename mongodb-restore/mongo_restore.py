#!/usr/bin/env python3
"""
MongoDB Restore Script with S3 Support
Restore MongoDB databases or collections from backups with Kubernetes integration

Usage:
  # Restore full database from S3 (AWS)
  python3 mongo_restore.py -n mongodb -d admin --s3 s3://bucket/backups/admin.tar.gz --profile myprofile

  # Restore with MongoDB authentication (root user)
  python3 mongo_restore.py -n mongodb -d admin \
    --s3 s3://backup-production-mongodb/mongodump/20251009/admin-20251009-000447.gz \
    --profile velero-ovh \
    --endpoint-url https://s3.gra.perf.cloud.ovh.net \
    --mongo-user root \
    --mongo-password 'your-password'

  # Restore full database from S3 (OVH Cloud)
  python3 mongo_restore.py -n mongodb -d admin \
    --s3 s3://backup-production-mongodb/mongodump/20251009/admin-20251009-000447.gz \
    --profile velero-ovh \
    --endpoint-url https://s3.gra.perf.cloud.ovh.net

  # Restore full database from local file
  python3 mongo_restore.py -n mongodb -d admin --backup /path/to/admin.tar.gz

  # Restore specific collection with auth
  python3 mongo_restore.py -n mongodb -d admin -c users \
    --backup /path/to/admin.tar.gz \
    --mongo-user root --mongo-password 'password'

  # Restore with different source database name
  python3 mongo_restore.py -n mongodb -d admin-new --source-db admin --backup /path/to/admin.tar.gz
"""

import argparse
import subprocess
import sys
import os
import json
import tempfile
import shutil
import time
from pathlib import Path
from typing import Optional, Dict, List, Tuple


class Colors:
    """Terminal color codes"""
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    RESET = '\033[0m'
    BOLD = '\033[1m'


class MongoRestoreManager:
    """Manages MongoDB restore operations in Kubernetes"""

    def __init__(
        self,
        namespace: str,
        database: str,
        collection: Optional[str] = None,
        backup_path: Optional[str] = None,
        s3_path: Optional[str] = None,
        aws_profile: Optional[str] = None,
        s3_endpoint: Optional[str] = None,
        source_db: Optional[str] = None,
        source_collection: Optional[str] = None,
        mongo_pod: Optional[str] = None,
        mongo_service: str = "mongodb",
        mongo_user: Optional[str] = None,
        mongo_password: Optional[str] = None,
        mongo_auth_db: str = "admin",
        dry_run: bool = False,
        skip_confirm: bool = False
    ):
        self.namespace = namespace
        self.database = database
        self.collection = collection
        self.backup_path = backup_path
        self.s3_path = s3_path
        self.aws_profile = aws_profile
        self.s3_endpoint = s3_endpoint
        self.source_db = source_db or database
        self.source_collection = source_collection or collection  # Source collection name in backup
        self.mongo_pod = mongo_pod
        self.mongo_service = mongo_service
        self.mongo_user = mongo_user
        self.mongo_password = mongo_password
        self.mongo_auth_db = mongo_auth_db
        self.dry_run = dry_run
        self.skip_confirm = skip_confirm
        self.temp_dir = None

    def log(self, message: str, color: str = Colors.RESET, prefix: str = "INFO"):
        """Print formatted log message"""
        timestamp = time.strftime("%H:%M:%S")
        print(f"{Colors.CYAN}[{timestamp}]{Colors.RESET} {color}[{prefix}]{Colors.RESET} {message}")
        sys.stdout.flush()

    def error(self, message: str):
        """Print error message and exit"""
        self.log(message, Colors.RED, "ERROR")
        sys.exit(1)

    def success(self, message: str):
        """Print success message"""
        self.log(message, Colors.GREEN, "SUCCESS")

    def warning(self, message: str):
        """Print warning message"""
        self.log(message, Colors.YELLOW, "WARNING")

    def run_command(self, cmd: str, check: bool = True, capture_output: bool = True) -> Tuple[int, str, str]:
        """Execute shell command and return result"""
        self.log(f"Running: {cmd}", Colors.BLUE, "CMD")
        
        if self.dry_run:
            self.log("Dry-run mode: Command not executed", Colors.YELLOW, "DRY-RUN")
            return 0, "", ""

        try:
            result = subprocess.run(
                cmd,
                shell=True,
                capture_output=capture_output,
                text=True,
                timeout=300
            )
            
            if check and result.returncode != 0:
                self.error(f"Command failed with exit code {result.returncode}\nError: {result.stderr}")
            
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            self.error("Command timed out after 300 seconds")
        except Exception as e:
            self.error(f"Command execution failed: {e}")

    def validate_kubectl_context(self) -> str:
        """Validate kubectl is configured and get current context"""
        self.log("Validating kubectl context...")
        
        returncode, stdout, stderr = self.run_command("kubectl config current-context")
        if returncode != 0:
            self.error("kubectl is not configured or no context is set")
        
        context = stdout.strip()
        self.success(f"Using kubectl context: {context}")
        return context

    def validate_namespace(self) -> bool:
        """Validate namespace exists"""
        self.log(f"Validating namespace '{self.namespace}'...")
        
        returncode, stdout, stderr = self.run_command(
            f"kubectl get namespace {self.namespace} -o json"
        )
        
        if returncode != 0:
            self.error(f"Namespace '{self.namespace}' does not exist")
        
        ns_data = json.loads(stdout)
        if ns_data.get('status', {}).get('phase') != 'Active':
            self.error(f"Namespace '{self.namespace}' is not active")
        
        self.success(f"Namespace '{self.namespace}' is active")
        return True

    def find_mongo_pod(self) -> str:
        """Find MongoDB pod in namespace"""
        self.log(f"Looking for MongoDB pod in namespace '{self.namespace}'...")
        
        if self.mongo_pod:
            # Validate provided pod name
            returncode, stdout, stderr = self.run_command(
                f"kubectl get pod {self.mongo_pod} -n {self.namespace} -o json"
            )
            if returncode == 0:
                pod_data = json.loads(stdout)
                if pod_data.get('status', {}).get('phase') == 'Running':
                    self.success(f"Using specified MongoDB pod: {self.mongo_pod}")
                    return self.mongo_pod
            self.error(f"Specified pod '{self.mongo_pod}' not found or not running")
        
        # Auto-detect MongoDB pod
        returncode, stdout, stderr = self.run_command(
            f"kubectl get pods -n {self.namespace} -l app={self.mongo_service} -o json"
        )
        
        if returncode != 0:
            # Try without label selector
            returncode, stdout, stderr = self.run_command(
                f"kubectl get pods -n {self.namespace} -o json"
            )
        
        pods_data = json.loads(stdout)
        mongo_pods = []
        
        for pod in pods_data.get('items', []):
            pod_name = pod['metadata']['name']
            phase = pod.get('status', {}).get('phase')
            
            # Look for pods with 'mongo' in name
            if 'mongo' in pod_name.lower() and phase == 'Running':
                mongo_pods.append(pod_name)
        
        if not mongo_pods:
            self.error(f"No running MongoDB pods found in namespace '{self.namespace}'")
        
        if len(mongo_pods) > 1:
            self.warning(f"Multiple MongoDB pods found: {', '.join(mongo_pods)}")
            self.log(f"Using first pod: {mongo_pods[0]}")
        
        selected_pod = mongo_pods[0]
        self.success(f"Found MongoDB pod: {selected_pod}")
        return selected_pod

    def get_mongo_auth_string(self) -> str:
        """Build MongoDB authentication string"""
        if not self.mongo_user or not self.mongo_password:
            return ""
        
        # For mongosh/mongo commands
        return f"-u {self.mongo_user} -p '{self.mongo_password}' --authenticationDatabase {self.mongo_auth_db}"
    
    def get_mongorestore_auth_string(self) -> str:
        """Build mongorestore authentication string"""
        if not self.mongo_user or not self.mongo_password:
            return ""
        
        # For mongorestore commands
        return f"--username={self.mongo_user} --password='{self.mongo_password}' --authenticationDatabase={self.mongo_auth_db}"

    def validate_mongo_connection(self, pod_name: str) -> bool:
        """Validate MongoDB is accessible in the pod"""
        self.log("Validating MongoDB connection...")
        
        auth_str = self.get_mongo_auth_string()
        
        returncode, stdout, stderr = self.run_command(
            f"kubectl exec -n {self.namespace} {pod_name} -- mongosh {auth_str} --quiet --eval 'db.version()'"
        )
        
        if returncode != 0:
            # Try with mongo (older versions)
            returncode, stdout, stderr = self.run_command(
                f"kubectl exec -n {self.namespace} {pod_name} -- mongo {auth_str} --quiet --eval 'db.version()'"
            )
        
        if returncode != 0:
            self.error("Cannot connect to MongoDB in the pod. Check credentials if authentication is enabled.")
        
        version = stdout.strip()
        self.success(f"MongoDB connection successful (version: {version})")
        if self.mongo_user:
            self.log(f"Authenticated as user: {self.mongo_user}", Colors.GREEN)
        return True

    def download_from_s3(self, s3_path: str, local_path: str) -> bool:
        """Download backup from S3"""
        self.log(f"Downloading backup from S3: {s3_path}")
        
        # Build AWS CLI command with optional parameters
        profile_arg = f"--profile {self.aws_profile}" if self.aws_profile else ""
        endpoint_arg = f"--endpoint-url={self.s3_endpoint}" if self.s3_endpoint else ""
        
        cmd = f"aws s3 cp {s3_path} {local_path} {profile_arg} {endpoint_arg}".strip()
        
        returncode, stdout, stderr = self.run_command(cmd)
        
        if returncode != 0:
            self.error(f"Failed to download from S3: {stderr}")
        
        # Verify file exists and has content
        if not os.path.exists(local_path) or os.path.getsize(local_path) == 0:
            self.error("Downloaded file is empty or does not exist")
        
        file_size = os.path.getsize(local_path) / (1024 * 1024)  # MB
        self.success(f"Downloaded backup file ({file_size:.2f} MB)")
        return True

    def extract_backup(self, backup_file: str, extract_dir: str) -> str:
        """Extract backup file (supports .tar.gz, .tgz, and .gz formats)"""
        self.log(f"Extracting backup file: {backup_file}")
        
        # Determine extraction method based on file extension
        if backup_file.endswith('.tar.gz') or backup_file.endswith('.tgz'):
            # Standard tar.gz format
            self.log("Detected tar.gz format")
            cmd = f"tar -xzf {backup_file} -C {extract_dir}"
            returncode, stdout, stderr = self.run_command(cmd)
            
            if returncode != 0:
                self.error(f"Failed to extract backup: {stderr}")
                
        elif backup_file.endswith('.gz'):
            # Plain gzip format (mongodump archives)
            self.log("Detected .gz format (gzip compressed)")
            
            # First, decompress the .gz file
            decompressed_file = os.path.join(extract_dir, os.path.basename(backup_file).replace('.gz', ''))
            self.log(f"Decompressing to: {decompressed_file}")
            
            cmd = f"gunzip -c {backup_file} > {decompressed_file}"
            returncode, stdout, stderr = self.run_command(cmd)
            
            if returncode != 0:
                self.error(f"Failed to decompress .gz file: {stderr}")
            
            # Try to extract as tar archive (most common case for mongodump backups)
            self.log("Attempting to extract as tar archive...")
            cmd = f"tar -xf {decompressed_file} -C {extract_dir} 2>/dev/null"
            returncode, stdout, stderr = self.run_command(cmd, check=False)
            
            if returncode == 0:
                # Successfully extracted as tar
                self.log("Successfully extracted tar archive")
                # Remove the intermediate tar file
                os.remove(decompressed_file)
            else:
                # Not a tar archive, this is a mongodump --archive file
                self.log("Not a tar archive - detected mongodump --archive format")
                
                # Check file size to provide better error message
                file_size = os.path.getsize(decompressed_file)
                self.log(f"Archive file size: {file_size} bytes")
                
                if file_size < 100:
                    self.warning(f"File is very small ({file_size} bytes) - might be metadata only, not actual data")
                
                # Keep the decompressed file as-is - it's a mongodump archive
                # We'll use it directly with mongorestore --archive
                self.log(f"Archive file preserved at: {decompressed_file}")
                
                # Store the archive path for later use
                self._archive_file = decompressed_file
        else:
            self.error("Backup file must be in .tar.gz, .tgz, or .gz format")
        
        # Check if we have an archive file (from .gz extraction)
        if hasattr(self, '_archive_file') and self._archive_file:
            # This is an archive file, return the directory containing it
            self.success(f"Archive file ready: {self._archive_file}")
            return extract_dir
        
        # Find the extracted directory (usually named after the database)
        extracted_items = os.listdir(extract_dir)
        if not extracted_items:
            self.error("Extracted backup is empty")
        
        # Look for directory matching source database name
        db_dir = None
        for item in extracted_items:
            item_path = os.path.join(extract_dir, item)
            if os.path.isdir(item_path):
                # Check if it matches source DB name or common patterns
                item_lower = item.lower()
                source_db_lower = self.source_db.lower()
                backup_name = os.path.basename(backup_file).split('-')[0].lower()
                
                if item_lower == source_db_lower or item_lower == backup_name or 'dump' in item_lower:
                    db_dir = item_path
                    break
        
        if not db_dir:
            # Use first directory found
            for item in extracted_items:
                item_path = os.path.join(extract_dir, item)
                if os.path.isdir(item_path):
                    db_dir = item_path
                    break
        
        if not db_dir:
            self.error("No valid database directory found in backup")
        
        self.success(f"Extracted backup to: {db_dir}")
        return db_dir

    def check_database_exists(self, pod_name: str, db_name: str) -> bool:
        """Check if database exists in MongoDB"""
        auth_str = self.get_mongo_auth_string()
        
        cmd = f"kubectl exec -n {self.namespace} {pod_name} -- mongosh {auth_str} --quiet --eval 'db.getMongo().getDBNames()'"
        returncode, stdout, stderr = self.run_command(cmd)
        
        if returncode != 0:
            # Try with mongo (older versions)
            cmd = f"kubectl exec -n {self.namespace} {pod_name} -- mongo {auth_str} --quiet --eval 'db.getMongo().getDBNames()'"
            returncode, stdout, stderr = self.run_command(cmd)
        
        if returncode != 0:
            self.warning("Cannot check if database exists")
            return False
        
        return db_name in stdout

    def check_collection_exists(self, pod_name: str, db_name: str, collection_name: str) -> bool:
        """Check if collection exists in database"""
        auth_str = self.get_mongo_auth_string()
        
        cmd = f"kubectl exec -n {self.namespace} {pod_name} -- mongosh {auth_str} --quiet {db_name} --eval 'db.getCollectionNames()'"
        returncode, stdout, stderr = self.run_command(cmd)
        
        if returncode != 0:
            # Try with mongo (older versions)
            cmd = f"kubectl exec -n {self.namespace} {pod_name} -- mongo {auth_str} --quiet {db_name} --eval 'db.getCollectionNames()'"
            returncode, stdout, stderr = self.run_command(cmd)
        
        if returncode != 0:
            self.warning("Cannot check if collection exists")
            return False
        
        return collection_name in stdout

    def confirm_overwrite(self, target: str, target_type: str = "database") -> bool:
        """Ask user confirmation for overwrite"""
        if self.skip_confirm:
            return True
        
        self.warning(f"{target_type.capitalize()} '{target}' already exists!")
        response = input(f"{Colors.YELLOW}Do you want to overwrite it? (yes/no): {Colors.RESET}").strip().lower()
        
        if response not in ['yes', 'y']:
            self.log("Restore cancelled by user", Colors.YELLOW)
            return False
        
        return True

    def copy_backup_to_pod(self, pod_name: str, local_path: str, pod_path: str) -> bool:
        """Copy backup files to MongoDB pod"""
        self.log(f"Copying backup to pod {pod_name}...")
        
        cmd = f"kubectl cp {local_path} {self.namespace}/{pod_name}:{pod_path}"
        returncode, stdout, stderr = self.run_command(cmd, capture_output=True)
        
        if returncode != 0:
            self.error(f"Failed to copy backup to pod: {stderr}")
        
        self.success("Backup copied to pod")
        return True

    def restore_database(self, pod_name: str, backup_dir: str) -> bool:
        """Restore full database using mongorestore"""
        self.log(f"Restoring database '{self.database}' from backup...")
        
        # Check if database exists
        db_exists = self.check_database_exists(pod_name, self.database)
        
        if db_exists:
            if not self.confirm_overwrite(self.database, "database"):
                return False
            drop_flag = "--drop"
            self.warning(f"Existing database '{self.database}' will be dropped and recreated")
        else:
            drop_flag = ""
            self.log(f"Creating new database '{self.database}'")
        
        # Get authentication string
        auth_str = self.get_mongorestore_auth_string()
        
        # Check if we have an archive file (set during extraction)
        if hasattr(self, '_archive_file') and self._archive_file:
            # This is a mongodump --archive file
            self.log("Using mongodump --archive format")
            
            # Get the filename relative to backup_dir
            archive_filename = os.path.basename(self._archive_file)
            pod_archive_path = f"/tmp/mongo_restore/{archive_filename}"
            
            self.log(f"Archive file on pod: {pod_archive_path}")
            
            # For archive format, use --archive flag
            if self.source_db != self.database:
                ns_options = f"--nsFrom '{self.source_db}.*' --nsTo '{self.database}.*'"
            else:
                # Even if same DB name, use nsFrom/nsTo to be explicit
                ns_options = f"--nsFrom '{self.source_db}.*' --nsTo '{self.database}.*'"
            
            restore_cmd = f"mongorestore {auth_str} {drop_flag} {ns_options} --archive={pod_archive_path}"
            
        else:
            # Directory-based restore (traditional mongodump format)
            self.log("Using directory-based mongodump format")
            
            # Prepare mongorestore command
            # If source DB is different from target, we need to restore with nsFrom and nsTo
            if self.source_db != self.database:
                ns_options = f"--nsFrom '{self.source_db}.*' --nsTo '{self.database}.*'"
            else:
                ns_options = f"--db {self.database}"
            
            restore_cmd = f"mongorestore {auth_str} {drop_flag} {ns_options} /tmp/mongo_restore"
        
        cmd = f"kubectl exec -n {self.namespace} {pod_name} -- {restore_cmd}"
        returncode, stdout, stderr = self.run_command(cmd, capture_output=True)
        
        if returncode != 0:
            self.error(f"Database restore failed: {stderr}")
        
        self.success(f"Database '{self.database}' restored successfully")
        self.log(f"Restore output:\n{stdout}", Colors.CYAN)
        return True

    def restore_collection(self, pod_name: str, backup_dir: str, collection_name: str) -> bool:
        """Restore specific collection using mongorestore"""
        self.log(f"Restoring collection '{collection_name}' in database '{self.database}'...")
        
        # Check if collection exists
        coll_exists = self.check_collection_exists(pod_name, self.database, collection_name)
        
        if coll_exists:
            if not self.confirm_overwrite(f"{self.database}.{collection_name}", "collection"):
                return False
            drop_flag = "--drop"
            self.warning(f"Existing collection '{collection_name}' will be dropped and recreated")
        else:
            drop_flag = ""
            self.log(f"Creating new collection '{collection_name}'")
        
        # Get authentication string
        auth_str = self.get_mongorestore_auth_string()
        
        # Check if we have an archive file (set during extraction)
        if hasattr(self, '_archive_file') and self._archive_file:
            # This is a mongodump --archive file
            self.log("Using mongodump --archive format for collection restore")
            
            # Get the filename relative to backup_dir
            archive_filename = os.path.basename(self._archive_file)
            pod_archive_path = f"/tmp/mongo_restore/{archive_filename}"
            
            self.log(f"Archive file on pod: {pod_archive_path}")
            
            # For archive format with single collection, use --nsInclude
            # nsInclude pattern: "database.collection"
            ns_include = f"{self.source_db}.{self.source_collection}"
            
            # Build namespace mapping for renaming
            # nsFrom: source_db.source_collection
            # nsTo: target_db.target_collection
            ns_from = f"{self.source_db}.{self.source_collection}"
            ns_to = f"{self.database}.{collection_name}"
            
            # Use nsFrom/nsTo to rename database and/or collection
            ns_options = f"--nsFrom '{ns_from}' --nsTo '{ns_to}' --nsInclude '{ns_include}'"
            
            restore_cmd = f"mongorestore {auth_str} {drop_flag} {ns_options} --archive={pod_archive_path}"
            
        else:
            # Directory-based restore (traditional mongodump format)
            self.log("Using directory-based mongodump format for collection restore")
            
            # Find the BSON file for the collection
            collection_file = os.path.join(backup_dir, f"{collection_name}.bson")
            
            if not os.path.exists(collection_file):
                # Look in subdirectory
                db_subdir = os.path.join(backup_dir, self.source_db)
                if os.path.exists(db_subdir):
                    collection_file = os.path.join(db_subdir, f"{collection_name}.bson")
            
            if not os.path.exists(collection_file):
                self.error(f"Collection file '{collection_name}.bson' not found in backup")
            
            # Prepare mongorestore command
            restore_cmd = f"mongorestore {auth_str} {drop_flag} --db {self.database} --collection {collection_name} /tmp/mongo_restore/{collection_name}.bson"
        
        cmd = f"kubectl exec -n {self.namespace} {pod_name} -- {restore_cmd}"
        returncode, stdout, stderr = self.run_command(cmd, capture_output=True)
        
        if returncode != 0:
            self.error(f"Collection restore failed: {stderr}")
        
        self.success(f"Collection '{collection_name}' restored successfully")
        self.log(f"Restore output:\n{stdout}", Colors.CYAN)
        return True

    def verify_restore(self, pod_name: str) -> bool:
        """Verify the restore was successful"""
        self.log("Verifying restore...")
        
        auth_str = self.get_mongo_auth_string()
        
        # Check database exists
        if not self.check_database_exists(pod_name, self.database):
            self.error(f"Database '{self.database}' not found after restore")
        
        # If specific collection was restored, verify it
        if self.collection:
            if not self.check_collection_exists(pod_name, self.database, self.collection):
                self.error(f"Collection '{self.collection}' not found after restore")
            
            # Get collection count
            cmd = f"kubectl exec -n {self.namespace} {pod_name} -- mongosh {auth_str} --quiet {self.database} --eval 'db.{self.collection}.countDocuments()'"
            returncode, stdout, stderr = self.run_command(cmd)
            
            if returncode == 0:
                count = stdout.strip()
                self.success(f"Collection '{self.collection}' contains {count} documents")
        else:
            # Get all collections in database
            cmd = f"kubectl exec -n {self.namespace} {pod_name} -- mongosh {auth_str} --quiet {self.database} --eval 'db.getCollectionNames()'"
            returncode, stdout, stderr = self.run_command(cmd)
            
            if returncode == 0:
                self.success(f"Database '{self.database}' collections: {stdout.strip()}")
        
        return True

    def cleanup(self):
        """Clean up temporary files"""
        if self.temp_dir and os.path.exists(self.temp_dir):
            self.log("Cleaning up temporary files...")
            try:
                shutil.rmtree(self.temp_dir)
                self.success("Cleanup completed")
            except Exception as e:
                self.warning(f"Failed to clean up temporary files: {e}")

    def run(self) -> bool:
        """Execute the restore workflow"""
        try:
            self.log(f"{Colors.BOLD}{'='*70}{Colors.RESET}")
            self.log(f"{Colors.BOLD}MongoDB Restore Manager{Colors.RESET}")
            self.log(f"{Colors.BOLD}{'='*70}{Colors.RESET}")
            
            # Step 1: Validate kubectl context
            context = self.validate_kubectl_context()
            
            # Step 2: Validate namespace
            self.validate_namespace()
            
            # Step 3: Find and validate MongoDB pod
            pod_name = self.find_mongo_pod()
            self.validate_mongo_connection(pod_name)
            
            # Step 4: Prepare backup file
            self.temp_dir = tempfile.mkdtemp(prefix="mongo_restore_")
            self.log(f"Using temporary directory: {self.temp_dir}")
            
            if self.s3_path:
                # Download from S3
                # Preserve original extension
                original_filename = os.path.basename(self.s3_path)
                backup_file = os.path.join(self.temp_dir, original_filename)
                self.download_from_s3(self.s3_path, backup_file)
            elif self.backup_path:
                # Use local file
                if not os.path.exists(self.backup_path):
                    self.error(f"Backup file not found: {self.backup_path}")
                backup_file = self.backup_path
                file_size = os.path.getsize(backup_file) / (1024 * 1024)
                self.log(f"Using local backup file ({file_size:.2f} MB)")
            else:
                self.error("No backup source specified. Use --backup or --s3")
            
            # Step 5: Extract backup
            extract_dir = os.path.join(self.temp_dir, "extracted")
            os.makedirs(extract_dir, exist_ok=True)
            backup_dir = self.extract_backup(backup_file, extract_dir)
            
            # Step 6: Copy backup to pod
            pod_backup_dir = "/tmp/mongo_restore"
            self.run_command(
                f"kubectl exec -n {self.namespace} {pod_name} -- mkdir -p {pod_backup_dir}"
            )
            
            # If we have an archive file, copy only that file
            # Otherwise, copy the entire directory
            if hasattr(self, '_archive_file') and self._archive_file:
                # Copy just the archive file
                archive_filename = os.path.basename(self._archive_file)
                pod_archive_path = f"{pod_backup_dir}/{archive_filename}"
                self.copy_backup_to_pod(pod_name, self._archive_file, pod_archive_path)
                self.log(f"Archive file copied to pod: {pod_archive_path}")
            else:
                # Copy the entire extracted directory
                self.copy_backup_to_pod(pod_name, backup_dir, pod_backup_dir)
            
            # Step 7: Perform restore
            if self.collection:
                # Restore specific collection
                self.restore_collection(pod_name, pod_backup_dir, self.collection)
            else:
                # Restore full database
                self.restore_database(pod_name, pod_backup_dir)
            
            # Step 8: Verify restore
            self.verify_restore(pod_name)
            
            # Step 9: Cleanup pod backup directory
            self.log("Cleaning up pod backup directory...")
            self.run_command(
                f"kubectl exec -n {self.namespace} {pod_name} -- rm -rf {pod_backup_dir}"
            )
            
            self.log(f"{Colors.BOLD}{'='*70}{Colors.RESET}")
            self.success(f"{Colors.BOLD}Restore completed successfully!{Colors.RESET}")
            self.log(f"{Colors.BOLD}{'='*70}{Colors.RESET}")
            
            return True
            
        except KeyboardInterrupt:
            self.log("\nRestore interrupted by user", Colors.YELLOW)
            return False
        except Exception as e:
            self.error(f"Unexpected error: {e}")
            return False
        finally:
            self.cleanup()


def main():
    parser = argparse.ArgumentParser(
        description='MongoDB Restore Manager - Restore MongoDB databases from backups',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Restore database from S3
  %(prog)s -n mongodb -d admin --s3 s3://my-backups/admin.tar.gz --profile prod

  # Restore database from local file
  %(prog)s -n mongodb -d admin --backup /backups/admin.tar.gz

  # Restore specific collection
  %(prog)s -n mongodb -d admin -c users --backup /backups/admin.tar.gz

  # Restore with different database name
  %(prog)s -n mongodb -d admin-new --source-db admin --s3 s3://backups/admin.tar.gz

  # Dry-run mode (test without making changes)
  %(prog)s -n mongodb -d admin --backup /backups/admin.tar.gz --dry-run
        """
    )
    
    # Required arguments
    parser.add_argument(
        '-n', '--namespace',
        required=True,
        help='Kubernetes namespace where MongoDB is running'
    )
    
    parser.add_argument(
        '-d', '--database',
        required=True,
        help='Target database name (will be created if it does not exist)'
    )
    
    # Optional arguments
    parser.add_argument(
        '-c', '--collection',
        help='Specific collection to restore (optional, restores full database if not specified)'
    )
    
    parser.add_argument(
        '--backup',
        help='Path to local backup file (.tar.gz)'
    )
    
    parser.add_argument(
        '--s3',
        help='S3 path to backup file (e.g., s3://bucket/path/backup.tar.gz)'
    )
    
    parser.add_argument(
        '--profile',
        help='AWS profile to use for S3 operations'
    )
    
    parser.add_argument(
        '--endpoint-url',
        dest='endpoint_url',
        help='Custom S3 endpoint URL (e.g., https://s3.gra.perf.cloud.ovh.net for OVH)'
    )
    
    parser.add_argument(
        '--source-db',
        help='Source database name in backup (if different from target database)'
    )
    
    parser.add_argument(
        '--source-collection',
        help='Source collection name in backup (if different from target collection, requires -c)'
    )
    
    parser.add_argument(
        '--mongo-pod',
        help='Specific MongoDB pod name (auto-detected if not provided)'
    )
    
    parser.add_argument(
        '--mongo-service',
        default='mongodb',
        help='MongoDB service name for pod discovery (default: mongodb)'
    )
    
    parser.add_argument(
        '--mongo-user',
        help='MongoDB username for authentication (e.g., root)'
    )
    
    parser.add_argument(
        '--mongo-password',
        help='MongoDB password for authentication'
    )
    
    parser.add_argument(
        '--mongo-auth-db',
        default='admin',
        help='MongoDB authentication database (default: admin)'
    )
    
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Test mode - show what would be done without making changes'
    )
    
    parser.add_argument(
        '--yes', '-y',
        action='store_true',
        dest='skip_confirm',
        help='Skip confirmation prompts (auto-confirm overwrites)'
    )
    
    args = parser.parse_args()
    
    # Validate arguments
    if not args.backup and not args.s3:
        parser.error("Either --backup or --s3 must be specified")
    
    if args.backup and args.s3:
        parser.error("Cannot specify both --backup and --s3")
    
    if args.s3 and not args.s3.startswith('s3://'):
        parser.error("S3 path must start with 's3://'")
    
    if args.source_collection and not args.collection:
        parser.error("--source-collection requires -c/--collection to be specified")
    
    # Create restore manager
    manager = MongoRestoreManager(
        namespace=args.namespace,
        database=args.database,
        collection=args.collection,
        backup_path=args.backup,
        s3_path=args.s3,
        aws_profile=args.profile,
        s3_endpoint=args.endpoint_url,
        source_db=args.source_db,
        source_collection=args.source_collection,
        mongo_pod=args.mongo_pod,
        mongo_service=args.mongo_service,
        mongo_user=args.mongo_user,
        mongo_password=args.mongo_password,
        mongo_auth_db=args.mongo_auth_db,
        dry_run=args.dry_run,
        skip_confirm=args.skip_confirm
    )
    
    # Run restore
    success = manager.run()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

