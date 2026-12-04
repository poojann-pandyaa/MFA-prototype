# Contributing

All changes reach `main` through a pull request. Nobody pushes to `main` directly, and you never need access to the
VM or Jenkins.

## The cycle

1. Make a branch from the latest `main`: `git switch -c fix/short-name origin/main`
2. Commit, push the branch, and open a pull request against `main`. Fill in the template.
3. Wait for one approval and green checks (`tests` for Python, `apk` for Android). Resolve every review conversation.
   Changes to `Jenkinsfile`, `deploy/`, `.github/` or `mfa-android/app/build.gradle.kts` need the owner's approval;
   anything else can be approved by any collaborator.
4. Merge. A new push to the branch after an approval dismisses it, so ask again.

Pull requests from forks are welcome and follow the same rules.

## Test locally before you push

```bash
pytest
```

```bash
cd mfa-android && ./gradlew :app:testDebugUnitTest
```

Run `pytest` from the repository root.

## Never commit secrets

No `deploy/.env*` files, keystores (`*.jks`, `*.keystore`), passwords, API keys or tokens. If one slips into a
commit, tell the owner straight away: deleting it in a later commit does not remove it from history.

## What happens after a merge

Jenkins picks up the new `main` and:

1. runs the tests again,
2. deploys the testing stack and smoke-tests it,
3. deploys production,
4. publishes a GitHub Release with the next APK version.

The result shows on the merged commit on GitHub as the `jenkins/deploy` status. If it is red, the owner looks at
Jenkins; you do not need to.

## Adding a developer (owner only)

```bash
gh api -X PUT repos/poojann-pandyaa/MFA-prototype/collaborators/<user> -f permission=push
```

They get an email invitation and can open pull requests once they accept it.
