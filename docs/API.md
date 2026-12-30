# The API, step by step

These commands do what the [demo](../README.md#run-it-yourself) does: test two versions of an app and ask the gate. Run
them in Bash, on Windows in Git Bash, from the repository's root, with the stack from the README running. The complete
list of routes is at http://127.0.0.1:8020/docs.

`field` is a small helper that reads one value from a reply.

```bash
API=http://127.0.0.1:8020
ADMIN="Authorization: Bearer local-dev-admin-key"
JSON="Content-Type: application/json"
field() { python -c "import json, sys; sys.stdout.write(str(json.load(sys.stdin)['$1']))"; }
```

**1. Create a project, then a key for it.** Only the admin key can do this. The new key is shown once.

```bash
PROJECT=$(curl -sf $API/projects -H "$ADMIN" -H "$JSON" \
  -d '{"name": "Support by curl", "environment": "test", "app_type": "rag"}' | field id)
KEY="Authorization: Bearer $(curl -sf $API/projects/$PROJECT/api-keys -H "$ADMIN" -H "$JSON" \
  -d '{"scopes": ["read", "write"]}' | field key)"
```

**2. Import the cases.** Create a dataset, add a version, and publish it. A published version never changes.

```bash
DATASET=$(curl -sf $API/datasets -H "$KEY" -H "$JSON" -d '{"name": "support"}' | field id)
VERSION=$(python -c "import json; print(json.dumps({'split': 'holdout', 'cases': [json.loads(line) for line in open('demo/data/support_v1.jsonl', encoding='utf-8')]}))" \
  | curl -sf $API/datasets/$DATASET/versions -H "$KEY" -H "$JSON" -d @- | field id)
curl -sf -X POST $API/dataset-versions/$VERSION/publish -H "$KEY"
```

**3. Save the two configurations and start a run for each.** With an `Idempotency-Key`, a repeated request does not start
a second run.

```bash
GOOD=$(curl -sf $API/configs -H "$KEY" -H "$JSON" -d @demo/configs/good.json | field id)
WEAK=$(curl -sf $API/configs -H "$KEY" -H "$JSON" -d @demo/configs/weak.json | field id)
start() { curl -sf $API/runs -H "$KEY" -H "$JSON" -H "Idempotency-Key: first-try-$1" \
  -d "{\"dataset_version_id\": \"$VERSION\", \"config_id\": \"$1\"}" | field id; }
BASELINE=$(start $GOOD)
CANDIDATE=$(start $WEAK)
```

**4. Wait for both.** A run ends as `completed`, `failed` or `cancelled`.

```bash
for RUN in $BASELINE $CANDIDATE; do
  until curl -sf $API/runs/$RUN -H "$KEY" | field status | grep -qE "completed|failed|cancelled"; do sleep 1; done
done
```

**5. Compare them.** Each evaluator gets the change, its 95% interval and a verdict.

```bash
curl -sf "$API/comparisons?baseline=$BASELINE&candidate=$CANDIDATE" -H "$KEY"
```

**6. Ask the release gate.** The reply holds `"passed": false` and the reason for every check. The gate's own answer is
always status 201; `evalforge gate` turns it into an exit code for CI.

```bash
POLICY=$(curl -sf $API/gate-policies -H "$KEY" -H "$JSON" -d @demo/policies/support.json | field id)
curl -sf $API/runs/$CANDIDATE/gate -H "$KEY" -H "$JSON" \
  -d "{\"policy_id\": \"$POLICY\", \"baseline_run_id\": \"$BASELINE\"}"
```

**7. Save the report.** `format` is `markdown`, `json` or `csv`.

```bash
curl -sf "$API/runs/$CANDIDATE/export?format=markdown" -H "$KEY" -o report.md
```

## Good to know

- An error always looks like `{"error": {"code", "message", "details", "request_id"}}`.
- Lists give `next_cursor`. Send it back as `cursor` for the next page; `null` means the end.
- A key works in one project. Another project's data answers 404, as if it did not exist.
- `-f` makes curl stop on an error without showing it. Leave it out to read the message.
