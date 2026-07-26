# GitHub upload guide for v0.9.0-beta.1

## A. Update the repository source

1. Open the existing GitHub repository.
2. If the previous public repository is disposable, upload the contents of the `Gwendolyn-v0.9.0-beta.1` source folder to the repository root, preserving `.github`, `src`, `tests` and `docs`.
3. Prefer GitHub Desktop or command-line Git for a whole-project update; browser upload is suitable only for a modest number of files.
4. Commit with the message:

   `Release Gwendolyn v0.9.0-beta.1 public beta`

5. Push to the default branch.
6. Open the Actions tab and confirm the Test workflow passes.

## B. Create the GitHub release

1. Open the repository’s **Releases** page.
2. Select **Draft a new release**.
3. Choose **Create new tag** and enter:

   `v0.9.0-beta.1`

4. Release title:

   `Gwendolyn v0.9.0-beta.1 — Windows Public Beta`

5. Paste the contents of `RELEASE_NOTES_v0.9.0-beta.1.md` into the release description.
6. Mark the release as **pre-release**.
7. Attach:

   - `Gwendolyn-v0.9.0-beta.1-Windows-Source.zip`
   - `Gwendolyn-v0.9.0-beta.1-Windows-Source.zip.sha256.txt`

8. Save as a draft first. Download the attached ZIP once and verify it opens.
9. Publish the release.

## C. Suggested repository settings

- Enable Issues.
- Enable Discussions if you want informal design and compatibility conversation.
- Keep the supplied issue templates.
- Add repository topics such as `restim`, `tcode`, `haptics`, `howl`, `funscript`, `windows`, and `local-first` where appropriate.
- Add a brief repository description: `Local Windows session conductor for Vector, ReStim, Howl and supported sources.`

## D. ReStim Discord announcement

After the release is published, replace `<release link>` in `COMMUNITY_ANNOUNCEMENT_v0.9.0-beta.1.md` with the GitHub release URL and post it with one or two screenshots.
