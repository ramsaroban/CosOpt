# Safety Model

CosOpt recommends changes to cloud infrastructure, so a wrong recommendation, or a command that runs by
accident, could delete data or take down a workload. CosOpt is designed to be **incapable of changing
infrastructure** and **honest about what it does not know**.

## Guarantees

| Guarantee | How it is enforced |
|---|---|
| No connection to AWS | The application code imports no AWS SDK, HTTP client or socket library. boto3/botocore is used only in one test, offline, to check generated Boto3 calls against the AWS service model. |
| No credentials | No setting, endpoint or UI asks for AWS keys, and `.env.example` explicitly says not to add them. Analysis uses only uploaded files. |
| Nothing is executed | Generated CLI commands and Boto3 scripts are stored and displayed as **text**. The backend contains no `subprocess`, `os.system`, `eval` or `exec`. "Simulate" only writes a log. |
| Simulation is labelled as simulation | Every simulation log line is prefixed `[SIMULATED]` and ends with *"SIMULATED - not executed. No AWS API was called and no resource was changed."* The API returns `aws_api_called: false` and `execution_mode: "simulation_only"`. The UI never claims a resource was remediated. |
| No LLM | Every finding comes from explicit rules (`OPTIMIZATION_RULES.md`). `/api/health` and every analysis summary report `llm_used: false`. |
| No invented data | Missing inputs produce `insufficient_data` findings that say what to upload. Missing values are shown as "not provided", never guessed. A billed cost of zero or a net credit is not replaced with a list price. |

## Command generation safety

`backend/app/remediation/`:

1. **Allow-list validation before generation.** Instance IDs must match `^i-([0-9a-f]{8}|[0-9a-f]{17})$`,
   volume IDs `^vol-([0-9a-f]{8}|[0-9a-f]{17})$`, regions must be in the list of known AWS regions, and
   instance types must match `family.size` and exist in the reference table. If any check fails, no
   commands are generated, and the finding gets a warning explaining why.
2. **Fixed templates only.** Commands are assembled from fixed templates with validated values
   interpolated. No free text from uploaded files (names, tags, descriptions) is ever placed in a command,
   so a crafted CSV cannot inject shell fragments.
3. **Explicit region** on every command. Nothing relies on a default profile or region.
4. **Verify, then dry-run, then act.** Each plan starts by re-describing the resource (state can change
   after an export), includes `--dry-run` steps, and orders actions safely: snapshot before delete, wait
   for the snapshot to complete, stop before resize.
5. **Destructive steps are labelled.** Irreversible steps are flagged `destructive: true`, titled
   `DESTRUCTIVE: …`, and highlighted in red in the UI.
6. **Boto3 scripts default to `DRY_RUN = True`** and handle `DryRunOperation`. Someone who copies a
   script and runs it outside CosOpt still gets a permissions check, not a change.
7. **Checked against the AWS model.** Tests parse every generated Boto3 script with `ast`, and check that
   every `ec2.<method>()` call is a real operation in botocore's offline EC2 service model. CLI templates are
   covered by tests asserting resource-specific IDs, regions, dry-run steps and destructive labelling.

## Recommendation safety

- **Unattached EBS.** Deletion is recommended only when snapshot status *and* tags are known and no
  protection marker exists. Otherwise the action is snapshot-and-review. Protected volumes (for example
  a `DoNotDelete` tag) get no action, and their savings are excluded. Every finding warns that *a snapshot
  alone does not guarantee safe deletion*.
- **Idle EC2.** At least 7 days of CPU metrics are required. Every finding warns that stopping interrupts
  workloads. Production-tagged instances are high risk. High network traffic downgrades the finding to
  potential.
- **Rightsizing.** CPU alone never produces a resize. Memory metrics are required, the resize is one size
  down, and projected peaks must stay below 80 %. These findings are always *potential*, never confirmed
  savings.
- **High cost.** Informational only. A high cost is not called waste.
- **Savings** are labelled estimates, each with a documented method, source and assumptions. Each resource
  is counted once.

## Approval workflow

```
pending ──approve──► approved ──simulate──► simulated
   │
   └──reject───► rejected
```

- Only `pending` remediations can be approved or rejected, and only `approved` ones can be simulated.
  Invalid transitions return HTTP 409.
- **Destructive** remediations need `acknowledge_destructive: true` to be approved. In the UI, the Approve
  button stays disabled until the reviewer ticks a checkbox acknowledging that the action is irreversible.
- The reviewer name, note and timestamps are recorded. A rejected remediation can never be simulated.

## Data handling

- Uploaded data is stored only in the local SQLite file (`backend/data/cosopt.db`), which is
  git-ignored. No data leaves the machine, and there is no telemetry.
- CORS allows only the local dashboard origins by default (`COSOPT_CORS_ORIGINS`).
- Uploads are capped at 10 MB (`COSOPT_MAX_UPLOAD_MB`). Reported row errors are capped at 200 per upload.
- Individual uploads can be deleted, and *Reset all data* removes all uploads, runs, findings and
  remediations.
- The repository's sample data is **synthetic**: account `123456789012`, AWS's documentation placeholder,
  and made-up IDs. Real exports should not be committed; `.gitignore` excludes `.env*`, databases,
  `uploads/` and `private_data/`.

## Out of scope

CosOpt has no authentication, because it is intended to run locally for a single user. Do not expose the
API on a public network. Reviewing generated commands remains the responsibility of a qualified human. If
you copy a command and run it yourself, re-verify the resource state first, as every plan's step 1
instructs.
