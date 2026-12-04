// CI/CD for the adaptive MFA platform. Jenkins itself runs as a container on the target VM (deploy/jenkins/).
// Nothing is installed on the VM or in Jenkins: every tool runs in a container started through the host Docker socket.
//
// Every branch: static checks and unit tests. main, once those pass: the testing stack is deployed and smoke-tested, production then
// gets the very same images, and GitHub is asked to publish the Android release (.github/workflows/release.yml). Each step runs only
// if everything before it passed. The result is posted on the commit in GitHub (status "jenkins"), so developers see it on their PR
// or on main without a Jenkins login.
pipeline {
  // The controller container already has the Docker CLI + compose plugin, so no separate agent is needed.
  agent any

  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timeout(time: 90, unit: 'MINUTES')
    skipDefaultCheckout(true)          // the Checkout stage below wipes the workspace first
  }

  // The VM is on a private network, so GitHub webhooks cannot reach Jenkins: poll for new commits instead.
  // Talking to GitHub the other way (commit statuses, starting the release) is outbound and works.
  triggers { pollSCM('H/2 * * * *') }

  parameters {
    booleanParam(name: 'REQUIRE_APPROVAL', defaultValue: false,
                 description: 'Pause for a manual approval before deploying main to production')
  }

  environment {
    // Production checkout on the VM host (bind-mounted into this container at the same path). Set on the controller.
    AMFA_APP_DIR = "${env.AMFA_APP_DIR ?: '/home/iiitb/adaptive-mfa'}"
    GITHUB_REPO = "${env.GITHUB_REPO ?: 'poojann-pandyaa/MFA-prototype'}"
    // The testing stack's bank, as a phone reaches it; its certificate is checked against that stack's Caddy root.
    SMOKE_BANK = "${env.SMOKE_BANK ?: 'https://bank.test.172-16-203-75.sslip.io:8443'}"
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
        githubStatus('pending', 'Testing')
      }
    }

    stage('Static checks') {
      steps {
        sh '''#!/usr/bin/env bash
          set -eu
          # shell syntax of every deploy script
          for f in deploy/*.sh; do bash -n "$f"; echo "ok  $f"; done

          # Compose files must parse. Real secrets are not needed: give every ${VAR} a dummy value in a throwaway env
          # file, plus the empty bank env files the overlays expect. None of them is printed or kept.
          trap 'rm -f .ci.env deploy/demo-bank.env deploy/demo-bank.test.env' EXIT
          grep -ohE '\\$\\{[A-Z_][A-Z0-9_]*' deploy/docker-compose*.yml | tr -d '${' | sort -u | sed 's/$/=dummy/' > .ci.env
          : > deploy/demo-bank.env; : > deploy/demo-bank.test.env
          base="-f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml -f deploy/docker-compose.vm.yml"
          docker compose $base --env-file .ci.env config -q
          docker compose $base -f deploy/docker-compose.selfsigned.yml --env-file .ci.env config -q
          docker compose $base -f deploy/docker-compose.selfsigned.yml -f deploy/docker-compose.test.yml --env-file .ci.env config -q
          echo "compose config ok (production, self-signed, testing)"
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

    // Images are built inside ci-deploy.sh, tagged with the commit, once: production reuses what the testing stack ran.
    stage('Deploy testing') {
      when { allOf { branch 'main'; not { changeRequest() } } }
      steps {
        githubStatus('pending', 'Tests passed; deploying the testing stack')
        lock('amfa-deploy') {
          sh 'AMFA_STACK=test bash deploy/ci-deploy.sh "$GIT_SHA"'
        }
      }
    }

    stage('Smoke test') {
      when { allOf { branch 'main'; not { changeRequest() } } }
      steps {
        // New customers sign up, hand AMFA a phone key and pay through the bank, against the testing stack just deployed.
        // The CA file comes from the VM's checkout (same path on the host, where the Docker daemon resolves the mount).
        sh '''#!/usr/bin/env bash
          set -eu
          docker run --rm --name "amfa-ci-smoke-${BUILD_NUMBER}" \
            -e BANK="$SMOKE_BANK" -e SMOKE_NEW_ONLY=1 -e SMOKE_CA=/ca.crt \
            -v "$AMFA_APP_DIR/deploy/caddy-root.test.crt:/ca.crt:ro" \
            "$CI_IMAGE" python scripts/smoke_demo.py
        '''
      }
    }

    stage('Deploy production') {
      when { allOf { branch 'main'; not { changeRequest() } } }
      steps {
        script {
          githubStatus('pending', 'Testing stack passed; deploying production')
          if (params.REQUIRE_APPROVAL) {
            input message: "Deploy ${env.GIT_SHA.substring(0, 12)} to production?", ok: 'Deploy'
          }
          // One deploy at a time, and never cut one off midway. A failed deploy rolls production back by itself.
          lock('amfa-deploy') {
            sh 'AMFA_STACK=prod bash deploy/ci-deploy.sh "$GIT_SHA"'
          }
        }
      }
    }

    stage('Publish release') {
      when { allOf { branch 'main'; not { changeRequest() } } }
      steps {
        // GitHub builds the signed APKs and publishes the next version (release.yml). A problem here does not undo the deploy:
        // the build is marked unstable, and the release can be started by hand (Actions > release > Run workflow).
        catchError(buildResult: 'UNSTABLE', stageResult: 'UNSTABLE') {
          withCredentials([string(credentialsId: 'github-token', variable: 'GH_TOKEN')]) {
            sh '''#!/usr/bin/env bash
              set -eu
              [ -n "${GH_TOKEN:-}" ] || { echo "no GitHub token configured (GITHUB_TOKEN in deploy/jenkins/.env): release not started"; exit 1; }
              code=$(curl -sS -o dispatch.out -w '%{http_code}' -X POST \
                -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
                "https://api.github.com/repos/$GITHUB_REPO/actions/workflows/release.yml/dispatches" \
                -d "{\\"ref\\":\\"main\\",\\"inputs\\":{\\"sha\\":\\"$GIT_SHA\\"}}")
              [ "$code" = 204 ] || { echo "GitHub answered $code:"; cat dispatch.out; exit 1; }
              echo "release started for $GIT_SHA: https://github.com/$GITHUB_REPO/actions/workflows/release.yml"
            '''
          }
        }
      }
    }
  }

  post {
    success  { githubStatus('success', env.BRANCH_NAME == 'main' ? 'Tested, deployed to testing and production' : 'Tests passed') }
    unstable { githubStatus('success', 'Deployed; the Android release did not start (see the build)') }
    failure  { githubStatus('failure', 'Failed: see the first red stage (a failed deploy has rolled back)') }
    aborted  { githubStatus('error', 'Stopped before it finished') }
    always {
      // Only the per-build containers and test image; the deploy images are managed by ci-deploy.sh. Nothing sensitive is archived.
      sh '''
        docker rm -f "amfa-ci-test-${BUILD_NUMBER}" "amfa-ci-smoke-${BUILD_NUMBER}" >/dev/null 2>&1 || true
        docker rmi -f "$CI_IMAGE" >/dev/null 2>&1 || true
      '''
    }
  }
}

// Posts the build's state on the commit in GitHub (context "jenkins"). Skipped without a token; never fails the build.
def githubStatus(String state, String description) {
  if (!env.GIT_SHA) { return }
  try {
    withEnv(["GH_STATE=${state}", "GH_DESC=${description}"]) {
      withCredentials([string(credentialsId: 'github-token', variable: 'GH_TOKEN')]) {
        sh(label: "GitHub status: ${state}", script: '''#!/usr/bin/env bash
          [ -n "${GH_TOKEN:-}" ] || exit 0
          body=$(printf '{"state":"%s","context":"jenkins","description":"%.140s","target_url":"%s"}' "$GH_STATE" "$GH_DESC" "${BUILD_URL:-}")
          curl -sS -o /dev/null -w 'GitHub status %{http_code}\\n' -X POST \
            -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
            "https://api.github.com/repos/$GITHUB_REPO/statuses/$GIT_SHA" -d "$body" || true
        ''')
      }
    }
  } catch (err) {
    echo "GitHub status not posted: ${err}"
  }
}
