// CI/CD for the adaptive MFA platform. Jenkins itself runs as a container on the target VM (deploy/jenkins/).
// Nothing is installed on the VM or in Jenkins: every tool runs in a container started through the host Docker socket.
pipeline {
  // The controller container already has the Docker CLI + compose plugin, so no separate agent is needed.
  agent any

  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timeout(time: 60, unit: 'MINUTES')
    skipDefaultCheckout(true)          // the Checkout stage below wipes the workspace first
  }

  // The VM is on a private network, so GitHub webhooks cannot reach Jenkins: poll for new commits instead.
  triggers { pollSCM('H/2 * * * *') }

  parameters {
    booleanParam(name: 'REQUIRE_APPROVAL', defaultValue: false,
                 description: 'Pause for a manual approval before deploying main to the VM')
  }

  environment {
    // Production checkout on the VM host (bind-mounted into this container at the same path). Set on the controller.
    AMFA_APP_DIR = "${env.AMFA_APP_DIR ?: '/home/iiitb/adaptive-mfa'}"
  }

  stages {
    stage('Checkout') {
      steps {
        deleteDir()
        script {
          def scm = checkout scm
          env.GIT_SHA = scm.GIT_COMMIT
          // Docker tags must be lowercase [a-z0-9_.-]; the commit plus build number is unique and safe.
          env.CI_IMAGE = "amfa-ci:${env.GIT_SHA.substring(0, 12)}-${env.BUILD_NUMBER}"
        }
        echo "Building ${env.GIT_SHA} on ${env.BRANCH_NAME ?: 'unknown branch'}"
      }
    }

    stage('Static checks') {
      steps {
        sh '''#!/usr/bin/env bash
          set -eu
          # shell syntax of every deploy script
          for f in deploy/*.sh; do bash -n "$f"; echo "ok  $f"; done

          # Compose files must parse. Real secrets are not needed: give every ${VAR} a dummy value in a throwaway env
          # file, plus the empty demo-bank.env the demo overlay expects. Neither is printed or kept.
          trap 'rm -f .ci.env deploy/demo-bank.env' EXIT
          grep -ohE '\\$\\{[A-Z_][A-Z0-9_]*' deploy/docker-compose*.yml | tr -d '${' | sort -u | sed 's/$/=dummy/' > .ci.env
          : > deploy/demo-bank.env
          base="-f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml -f deploy/docker-compose.vm.yml"
          docker compose $base --env-file .ci.env config -q
          docker compose $base -f deploy/docker-compose.selfsigned.yml --env-file .ci.env config -q
          echo "compose config ok (with and without the self-signed overlay)"
        '''
      }
    }

    stage('Build CI image') {
      steps {
        // All Python deps live in this image (deploy/ci/Dockerfile.test); the VM and Jenkins have none.
        sh 'docker build -f deploy/ci/Dockerfile.test -t "$CI_IMAGE" .'
      }
    }

    stage('Test') {
      steps {
        // No bind mount: the Jenkins workspace path is not guaranteed to exist on the Docker host, so copy the report out.
        sh '''#!/usr/bin/env bash
          set -u
          mkdir -p reports && chmod 777 reports
          name="amfa-ci-test-${BUILD_NUMBER}"
          docker rm -f "$name" >/dev/null 2>&1 || true
          set +e
          docker run --name "$name" "$CI_IMAGE" python -m pytest --junitxml=/tmp/junit.xml
          rc=$?
          set -e
          docker cp "$name:/tmp/junit.xml" reports/junit.xml || echo "no junit report produced"
          docker rm -f "$name" >/dev/null 2>&1 || true
          exit $rc
        '''
      }
      post { always { junit allowEmptyResults: true, testResults: 'reports/junit.xml' } }
    }

    // Deploy images are built inside ci-deploy.sh (so the build and the rollback use the same compose invocation).
    stage('Deploy') {
      when {
        allOf {
          branch 'main'
          not { changeRequest() }
        }
      }
      steps {
        script {
          if (params.REQUIRE_APPROVAL) {
            input message: "Deploy ${env.GIT_SHA.substring(0, 12)} to the VM?", ok: 'Deploy'
          }
          // One deploy at a time, and never cut one off midway.
          lock('amfa-prod-deploy') {
            sh 'bash deploy/ci-deploy.sh "$GIT_SHA"'
          }
        }
      }
    }
  }

  post {
    always {
      // Only the per-build test image; the deploy images are managed by ci-deploy.sh. Nothing sensitive is archived.
      sh 'docker rmi -f "$CI_IMAGE" >/dev/null 2>&1 || true'
    }
    failure {
      echo 'Build failed. See the first red stage above; a failed Deploy has already rolled the VM back to the previous commit.'
    }
  }
}
