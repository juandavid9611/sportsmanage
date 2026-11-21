## What and why
<!-- 1-3 sentences. Link the issue or the PR it follows up, if any. -->

## Checklist
- [ ] I ran the checks of every part I touched (`make api-test`, or `cd web && yarn lint && yarn build`)
- [ ] No `.env` file, key, token or password is in this PR (CI scans for it, but check yourself)
- [ ] If I touched `infra/` (tables, permissions, env vars): I read "Adding or changing a DynamoDB table" in
      `api/CONTRIBUTING.md`, and I am NOT renaming or re-keying an existing table or stack
- [ ] If I touched money: `Decimal`, never `float`
- [ ] One thing per PR; unrelated fixes go in another PR

## How to test
<!-- Steps to try it, or "tests added: <file>" -->

## Screenshots
<!-- UI changes only -->

<!--
Reviewer (owner): api/, infra/ and .github/ changes need your approval (see .github/CODEOWNERS).
The `owner-review` label marks PRs that touch infra/, .github/, tools/, .claude/ or the Makefile.
Merge with "Create a merge commit" so the commit on develop is authored by the owner (Vercel Hobby).
-->
