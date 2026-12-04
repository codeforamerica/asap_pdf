# Hardened Container Image

## Context

- **Vanta flagged the old image.** It flagged many vulnerabilities in the ECR
  scan of the Rails app image, which was built on `ruby:<version>-slim`.
- **Most findings came from software the app doesn't need at runtime:**
  - The PostgreSQL client.
  - libvips and its image libraries.
  - sqlite3 and curl.
  - The Thruster Go binary.
  - Development and test gems.
  - The Python components' dependency manifests.
- **The scan covered only part of the image.**
  - The deploy workflow's plain `docker build` pushed an OCI image index.
  - Amazon Inspector reports an image index as `UNSUPPORTED_IMAGE`.
  - It scanned only the amd64 manifest inside the index.

## Decisions

### Build on Docker Hardened Images

- **Base images:**
  - The app stages use `dhi.io/ruby:<version>-dev`.
  - The build stage copies Node and Yarn from `dhi.io/node:<version>-dev` to
    compile assets. Nothing from the Node image reaches the final image.
- **We use the `-dev` variant, not the minimal runtime variant.** The runtime
  variant has no shell, and the app needs one:
  - `bin/docker-entrypoint` is a bash script.
  - ECS Exec sessions need a shell.
  - The runtime variant didn't clear the remaining high findings either, since
    Ruby still needs zlib and libyaml.
- **Bases are pinned by version tag, not digest.** Each build then picks up
  DHI's latest patched base for that Ruby or Node version.
- **Local builds need Docker Hub credentials** (`docker login dhi.io`).
  - CI logs in with the org secrets `DOCKER_HUB_USERNAME` and
    `DOCKER_HUB_READONLY_TOKEN`.
  - It reaches them through `secrets: inherit`.

### Ship only what runs in production

- **Runtime packages:** the image installs only `ca-certificates` and
  `libjemalloc2`.
- **Packages that are gone:**
  - curl. The load balancer health-checks `/up`, so nothing in the image needs
    it.
  - libvips. The app doesn't process images.
  - sqlite3. The app uses PostgreSQL.
  - libpq5. The precompiled `pg` gem bundles its own libpq.
- **Gems:** `BUNDLE_WITHOUT="development:test"` keeps development and test
  gems out.
- **Node files:** `node_modules`, `package.json` and `yarn.lock` are deleted
  after assets compile.
- **`.dockerignore`** excludes `python_components`, `spec`, `docs` and other
  files that aren't needed at runtime.

### Run as a non-root user

- **The app runs as DHI's built-in `nonroot` user (UID 65532).**
  - It owns only `db`, `log`, `storage`, `tmp` and `bin`.
  - The gem directory is owned by root, so the app can't change its own gems
    or Bundler settings.
- **ECS Exec sessions still run as root.** This is AWS behavior and the image
  can't change it ([ECS Exec considerations][ecs-exec]).
  - The goal is that the app process doesn't run as root.
  - Commands run over Exec, such as rake tasks, create files owned by root.

### Remove Thruster

- **Thruster served no production traffic.** The load balancer sends traffic
  straight to Puma on port 3000. Thruster listened on port 80 and, in the
  prod logs we checked, handled no requests.
- **Its Go binary carried a large share of the image's findings.**
- **The image now runs Puma directly** with `CMD ["./bin/rails", "server"]`.

### Build through the shared workflow

- **The `build_app` job** in `.github/workflows/deploy.yml` calls the shared
  `ecr-build-push.yaml`, pinned to a commit SHA. The `deploy` job deploys the
  image that `build_app` outputs.
- **The shared workflow pushes a single-platform manifest with no
  attestations**, so Inspector can scan the image by its tag.
- **The repository is `IMMUTABLE`**, and the workflow fails if the tag
  already exists.
- **Required settings:** an `AWS_ROLE_ARN` secret in the `staging` and `prod`
  environments. The shared workflow reads the role from `secrets`, not
  `vars`.

### Report the OS as Debian to Inspector

- **DHI changed its OS ID.** On 2026-11-29, DHI switched its Debian-based
  images to report `ID=dhi` in `/etc/os-release` (the Ruby
  [catalog change][dhi-ruby-cutover]).
- **Inspector stopped scanning the image.**
  - Inspector doesn't support that ID ([supported OS list][inspector-os]).
  - Every image built after the switch shows coverage `INACTIVE` /
    `UNSUPPORTED_OS`, so nothing was scanned and Vanta showed no findings.
- **The fix:** the `base` stage rewrites the `ID` line to `ID=debian`, and the
  build fails if the rewrite doesn't take. `ID_LIKE`, `PRETTY_NAME` and the
  packages are unchanged.

## Consequences

**Better:**

- The image is smaller and carries far fewer packages.
- The app doesn't run as root and can't modify its own gems.
- Inspector scans the whole image, by tag, so Vanta reflects what is actually
  deployed.
- The build uses the org-standard workflow and gets its fixes.

**Trade-offs:**

- **Inspector may under-report OS findings.** It checks DHI packages against
  Debian's advisory data, not Docker's DHI advisory feed. DHI rebuilds and
  patches its own packages, so the two sources can disagree.
  - [Docker Scout and Grype][dhi-scanners] read the DHI feed, but they read
    the `ID` line to decide that, so they will see this image as Debian too.
- **Some findings can't be fixed in our Dockerfile.** DHI has backported fixes
  for some vulnerabilities that Debian hasn't released yet, and a scanner that
  compares Debian versions still reports them. They clear when Debian ships
  the fixes and the image is rebuilt.
- **Rebuilds can change the base without a code change.** Because bases are
  pinned by tag, a later build of the same commit can use a newer DHI base.

## Open items

- **Remove the `ID` override** once Inspector supports `ID=dhi`.

## Checking the image

Confirm the image reports Debian:

```sh
docker run --rm --entrypoint cat <image> /etc/os-release
```

Confirm Inspector is scanning it. Expect `ACTIVE`, not `UNSUPPORTED_OS`:

```sh
REPO=asap-pdf-staging-app  # or asap-pdf-prod-app
TAG=<commit sha>

aws inspector2 list-coverage --output json --filter-criteria \
  "{\"ecrRepositoryName\":[{\"comparison\":\"EQUALS\",\"value\":\"$REPO\"}]}" \
  | jq -r --arg tag "$TAG" '.coveredResources[]
      | select((.resourceMetadata.ecrImage.tags // []) | index($tag))
      | [.scanStatus.statusCode, .scanStatus.reason] | @tsv'
```

Count findings from the full list:

```sh
aws ecr describe-image-scan-findings --repository-name "$REPO" \
  --image-id imageTag="$TAG" --output json \
  | jq -r '.imageScanFindings.enhancedFindings[].severity' | sort | uniq -c
```

> [!NOTE]
> Don't use the `findingSeverityCounts` summary in the same response. It
> appears to cover only the first page of findings.

Confirm the app process isn't running as root. In an ECS Exec session, run
the following and expect Puma at UID 65532:

```sh
grep -E '^(Name|Uid)' /proc/[0-9]*/status
```

[deployment]: deployment.md
[dhi-ruby-cutover]: https://github.com/docker-hardened-images/catalog/commit/7a65912
[dhi-scanners]: https://docs.docker.com/dhi/explore/scanner-integrations/
[ecs-exec]: https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ecs-exec.html
[inspector-os]: https://docs.aws.amazon.com/inspector/latest/user/supported.html
[shared-workflow]: https://github.com/codeforamerica/github-actions/blob/main/.github/workflows/ecr-build-push.yaml
