# AI-use disclosure and items that require the team

## 1. AI-use disclosure (for the team to confirm against course policy)

The team used an AI coding assistant (Anthropic Claude, through Claude Code) to help design, implement, test and
document this platform. This included code, SQL, infrastructure configuration, documentation, the presentation
generator and its draft speaker notes. All work ran in the team's environment and GitHub repository. Every reported
number comes from executed code on the real dataset, and the evidence is in `Docs/generated/` and in the GitHub
Actions logs.

**Action for the team:** check the ADSP 31011 / University of Chicago AI-use policy and the instructor's requirements
for disclosure, then adjust this statement (and add one to the slide deck or video if required). The repository
does not add AI branding to commits or deliverables. Two early commits (`8499bd3`, `b9414f7`) contain a co-author
trailer from before that preference was set; rewriting them requires a force-push, which the team can do or leave.

## 2. Items that need human participation or authorization

| Item | Why it needs a human | Where |
| --- | --- | --- |
| Record the 10-15 minute video with all three members on camera | requires the team | `Docs/09_Presentation_Script_and_Demo.md` |
| Add the video link | after recording | `README.md`, `Video/README.md` |
| Peer evaluation forms | confidential, individual | Canvas |
| Confirm speaking parts and roles on slides 18 and in the script | must reflect each member's real contribution | deck, Doc 09 |
| Individual contribution and commit history | the repository history was created from one account during this build; teammates' own contributions should be added by them | GitHub |
| Make the repository accessible to graders | currently **private** by request; the specification asks for a public or accessible repository | GitHub settings or collaborator invites |
| Instructor confirmation of the dataset change | the Week 4 scope named Kaggle Favorita and Snowflake; the build uses the supplied Mendeley data and Spark/Delta | email or office hours (see ADR-01/02) |
| Google Cloud deployment | needs an authorized project, billing and `gcloud auth`; deployment would create billable resources | `Docs/07_Cloud_Deployment.md` section 6 |
| Optional: grant the `user` token scope | lets the team check GitHub Actions minute usage from the CLI | `gh auth refresh -s user` |

## 3. What was verified, and how

| Claim type | Evidence |
| --- | --- |
| Pipeline works on the full dataset | clean-environment run and rerun logs; `Docs/08_Validation_and_Testing.md` |
| Numbers are correct | 40/40 reconciliation, 58/58 independent verification |
| Code quality | ruff lint, 34 pytest tests, 3 Terraform tests, CI on GitHub-hosted runners |
| Containers work | GitHub Actions end-to-end workflow (Docker build, full pipeline twice, verification, dashboard smoke test) |
| Cloud deployment | static validation only (fmt, validate, TFLint, plan tests with mocked providers, ShellCheck, dry run) |
