# Docker Deployment Spec

## ADDED Requirements

### Requirement: Docker Image Build

The system SHALL provide a Dockerfile that builds a runnable Docker image for Kanban Metrics application. The Dockerfile is designed for Linux environments (specifically 121 server).

#### Scenario: Successful image build
- **WHEN** developer runs `docker build -t kanban-metrics:latest .` in project root
- **THEN** system creates a Docker image named `kanban-metrics:latest`
- **AND** image includes Python 3.12 runtime
- **AND** image includes all dependencies from requirements.txt
- **AND** image exposes port 8000
- **AND** image can be started with `docker run`

#### Scenario: Minimal image size
- **WHEN** Dockerfile uses `python:3.12-slim` as base image
- **THEN** final image size is approximately 500-600MB
- **AND** build cache is cleaned using `--no-cache-dir` flag

#### Scenario: Environment compatibility
- **WHEN** image is built on Linux environment (121 server)
- **THEN** all dependencies install successfully
- **AND** psycopg2 compiles with gcc
- **AND** uvicorn starts correctly

### Requirement: Dockerfile Structure

The Dockerfile SHALL follow single-stage build pattern with clear sections.

#### Scenario: Standard Dockerfile sections
- **WHEN** reading Dockerfile
- **THEN** file starts with `FROM python:3.12-slim`
- **AND** sets `WORKDIR /app`
- **AND** installs system dependencies (gcc)
- **AND** installs Python dependencies from requirements.txt
- **AND** copies application code
- **AND** exposes port 8000
- **AND** sets CMD to start uvicorn

### Requirement: Container Startup

The container SHALL start the FastAPI application using uvicorn.

#### Scenario: Default startup command
- **WHEN** container starts without additional arguments
- **THEN** uvicorn starts with `--host 0.0.0.0 --port 8000`
- **AND** application listens on all interfaces
- **AND** API is accessible at port 8000

#### Scenario: Configuration via environment variable
- **WHEN** `CONFIG_PATH` environment variable is set
- **THEN** application loads configuration from specified path
- **AND** default value is `/app/config/settings.yaml.local`

### Requirement: Volume Mounts

The container SHALL support mounting configuration and log directories from host.

#### Scenario: Configuration directory mount
- **WHEN** host directory is mounted to `/app/config`
- **THEN** container can read configuration files from host
- **AND** sensitive settings are not packaged in image

#### Scenario: Log directory mount
- **WHEN** host directory is mounted to `/app/logs`
- **THEN** application writes logs to mounted directory
- **AND** logs persist after container restart

### Requirement: Docker Build Exclusions

The system SHALL provide .dockerignore file to exclude unnecessary files from build context.

#### Scenario: Standard exclusions
- **WHEN** .dockerignore is present
- **THEN** Python cache files are excluded (__pycache__, *.pyc)
- **AND** virtual environment directories are excluded (venv/, env/)
- **AND** IDE files are excluded (.vscode/, .idea/)
- **AND** test files and coverage reports are excluded
- **AND** documentation is excluded (docs/)
- **AND** log files are excluded (logs/, *.log)

#### Scenario: Security exclusions
- **WHEN** .dockerignore is present
- **THEN** configuration files with sensitive data are excluded
- **AND** .git directory is excluded
- **AND** .claude directory is excluded

### Requirement: Deployment Script

The system SHALL provide an automated update script for server deployment. The script is designed for 121 Linux server environment.

#### Scenario: Automated update workflow
- **WHEN** developer runs `deploy/update.sh` on server
- **THEN** script pulls latest code from git
- **AND** script builds new Docker image
- **AND** script stops and removes old container
- **AND** script starts new container with correct mounts
- **AND** script runs database migrations
- **AND** script verifies container is running

#### Scenario: Error handling
- **WHEN** any step in update script fails
- **THEN** script exits immediately (set -e)
- **AND** script does not proceed to next step
- **AND** error is visible to operator

#### Scenario: First deployment compatibility
- **WHEN** update script runs on first deployment
- **THEN** script does not fail when old container does not exist
- **AND** `|| true` handles missing container gracefully

### Requirement: Dependency Management

The system SHALL install all required Python dependencies including aiokafka.

#### Scenario: Complete dependency installation
- **WHEN** Dockerfile runs `pip install -r requirements.txt`
- **THEN** all FastAPI dependencies are installed
- **AND** aiokafka is installed (added to requirements.txt)
- **AND** SQLAlchemy and Alembic are installed
- **AND** all other project dependencies are installed

### Requirement: Database Migration Support

The container SHALL support running Alembic database migrations.

#### Scenario: Running migrations in container
- **WHEN** operator runs `docker run --rm kanban-metrics:latest alembic upgrade head`
- **THEN** container executes database migrations
- **AND** container exits after migrations complete
- **AND** database schema is updated to latest version

#### Scenario: Migration with volume mount
- **WHEN** migrations run with config directory mounted
- **THEN** migrations use configuration from mounted directory
- **AND** database connection settings are read correctly

### Requirement: External Service Access

The container SHALL access external PostgreSQL and Kafka services.

#### Scenario: Database access
- **WHEN** container starts with CONFIG_PATH set
- **THEN** application connects to PostgreSQL at configured host
- **AND** container can reach database on host network
- **AND** application performs database operations successfully

#### Scenario: Kafka access
- **WHEN** application initializes AI code consumer
- **THEN** container connects to Kafka at configured brokers
- **AND** consumer can consume messages from configured topic
