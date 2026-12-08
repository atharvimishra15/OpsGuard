pipeline {
    agent any

    environment {
        IMAGE_REPOSITORY = 'opsguard'
        CONTAINER_NAME = 'opsguard-container'
        DOCKER_NETWORK = 'opsguard-network'
        APP_PORT = '5000'
        STABLE_IMAGE_FILE = "${WORKSPACE}/deployment/.stable-image"
        APP_HEALTH_URL = 'http://opsguard-container:5000/health'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Dependency Installation') {
            steps {
                script {
                    docker.image('python:3.13-slim').inside(
                        "-v ${WORKSPACE}:/workspace -w /workspace"
                    ) {
                        sh 'python -m pip install --no-cache-dir -r requirements.txt'
                    }
                }
            }
        }

        stage('Automated Unit Testing') {
            steps {
                script {
                    docker.image('python:3.13-slim').inside(
                        "-v ${WORKSPACE}:/workspace -w /workspace"
                    ) {
                        sh 'python -m pip install --no-cache-dir -r requirements.txt && python -m pytest tests/test_app.py tests/test_decision.py tests/test_rollback.py -q'
                    }
                }
            }
        }

        stage('AI Component Testing') {
            steps {
                script {
                    docker.image('python:3.13-slim').inside(
                        "-v ${WORKSPACE}:/workspace -w /workspace"
                    ) {
                        sh 'python -m pip install --no-cache-dir -r requirements.txt && python -m pytest tests/test_anomaly.py -q'
                    }
                }
            }
        }

        stage('Docker Image Build') {
            steps {
                script {
                    env.IMAGE_TAG = "${IMAGE_REPOSITORY}:${BUILD_NUMBER}"
                    docker.build(env.IMAGE_TAG)
                }
            }
        }

        stage('Preserve Stable Image') {
            steps {
                script {
                    docker.image('docker:27-cli').inside(
                        "-v /var/run/docker.sock:/var/run/docker.sock -v ${WORKSPACE}:/workspace -w /workspace"
                    ) {
                        sh '''
                            mkdir -p deployment
                            if [ ! -f "$STABLE_IMAGE_FILE" ]; then
                                docker inspect -f '{{.Config.Image}}' "$CONTAINER_NAME" > "$STABLE_IMAGE_FILE" 2>/dev/null || true
                            fi
                        '''
                    }
                }
            }
        }

        stage('Deployment') {
            steps {
                script {
                    docker.image('docker:27-cli').inside(
                        "-v /var/run/docker.sock:/var/run/docker.sock -v ${WORKSPACE}:/workspace -w /workspace"
                    ) {
                        sh "./deployment/deploy.sh '${env.IMAGE_TAG}'"
                    }
                }
            }
        }

        stage('Health Verification') {
            steps {
                script {
                    docker.image('python:3.13-slim').inside(
                        "--network ${DOCKER_NETWORK} -v ${WORKSPACE}:/workspace -w /workspace -e APP_HEALTH_URL=${APP_HEALTH_URL} -e OPSGUARD_STABLE_IMAGE_FILE=${STABLE_IMAGE_FILE}"
                    ) {
                        sh 'python -m pip install --no-cache-dir -r requirements.txt && python -m deployment.rollback_manager verify "${IMAGE_TAG}"'
                    }
                }
            }
        }

        stage('Deployment Success') {
            steps {
                echo "Deployment succeeded and health was verified for ${env.IMAGE_TAG}"
            }
        }
    }

    post {
        failure {
            script {
                echo "Deployment or verification failed; invoking guarded rollback."
                docker.image('docker:27-cli').inside(
                    "-v /var/run/docker.sock:/var/run/docker.sock -v ${WORKSPACE}:/workspace -w /workspace"
                ) {
                    sh './deployment/rollback.sh'
                }
            }
        }
        always {
            echo "OpsGuard pipeline completed."
        }
    }
}
