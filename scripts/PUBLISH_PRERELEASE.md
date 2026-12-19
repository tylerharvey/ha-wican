# Publish the `v3.0.0.2-alpha` pre-release

The commit and annotated tag are in the local checkout. The integration domain is
`wican_eb`, and the manifest version is `3.0.0.2`.

## Put the rename on the default branch first

Home Assistant Marketplace reads a repository's default branch when it adds the
repository, not the files in a release tag. If `main` still has
`custom_components/wican`, Marketplace records the repository as domain `wican`
and refuses the install with:

```
The wican directory belongs to jay-oswald/ha-wican.
```

The local `main` branch already points at this commit. From the repository root on
a machine with GitHub push access, push the branch, `main`, and the tag first:

```bash
git push origin feat/remote-commands main v3.0.0.2-alpha
```

Then publish the release with one of:

```bash
# Authenticated GitHub CLI
./scripts/publish-prerelease.sh

# Or with a token instead of gh (token needs repo scope)
GITHUB_TOKEN=<token> ./scripts/publish-prerelease.sh
```

The script creates the GitHub Release for `v3.0.0.2-alpha` with the pre-release
flag set and generated release notes. It fails if the tag has not been pushed and
exits successfully if the release already exists.

Verify either with

```bash
gh release view v3.0.0.2-alpha
```

or by opening <https://github.com/tylerharvey/ha-wican/releases/tag/v3.0.0.2-alpha>.

## Installing the alpha in Home Assistant

The domain changed from the previous `wican` / `wican_precondition` names, so
existing config entries do not migrate.

If this repository was already added to Marketplace while `main` still contained
`wican`, remove the repository entry from Marketplace and add it again after the
push. Marketplace stores the domain it saw when the repository was added, so
editing the checkout alone does not replace that record.

If the old `wican` fork was installed, remove its integration and config entry
first, clean up `custom_components/wican` if it remains, then add this repository
and enable pre-releases to install `v3.0.0.2-alpha`. Add the `wican_eb` integration
again after the restart.
