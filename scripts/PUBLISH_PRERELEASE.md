# Publish the `v3.0.0.1-alpha` pre-release

The commit and annotated tag are in the local checkout. The integration domain is
`wican_eb`, and the manifest version remains `3.0.0.1`.

From the repository root on a machine with GitHub push access, push the branch and
tag first:

```bash
git push origin feat/remote-commands
git push origin v3.0.0.1-alpha
```

Then publish the release with one of:

```bash
# Authenticated GitHub CLI
./scripts/publish-prerelease.sh

# Or with a token instead of gh (token needs repo scope)
GITHUB_TOKEN=<token> ./scripts/publish-prerelease.sh
```

The script creates the GitHub Release for `v3.0.0.1-alpha` with the pre-release
flag set and generated release notes. It fails if the tag has not been pushed and
exits successfully if the release already exists.

Verify either with

```bash
gh release view v3.0.0.1-alpha
```

or by opening <https://github.com/tylerharvey/ha-wican/releases/tag/v3.0.0.1-alpha>.

## Installing the alpha in Home Assistant

The domain changed from the previous `wican` / `wican_precondition` names, so
existing config entries do not migrate. Remove the old integration's config entry
and `custom_components` directory, install this release (enable pre-releases in
HACS), and add the `wican_eb` integration again.
