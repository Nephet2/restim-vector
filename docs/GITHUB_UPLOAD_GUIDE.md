# GitHub Upload Guide for the Project Owner

This package is arranged so it can become a GitHub repository without moving files around.

## Simplest browser method

1. Sign in to GitHub.
2. Select **New repository**.
3. Suggested repository name: `restim-vector`.
4. Add a short description such as: `Experimental local bridge and bounded conversational control system for ReStim.`
5. Choose Public or Private.
6. Do **not** initialise with a README, licence or `.gitignore`; they are already included.
7. Create the repository.
8. On the empty repository page, choose **uploading an existing file**.
9. Open this extracted project folder in Windows Explorer.
10. Select the project contents, not the outer containing folder, and drag them onto the GitHub upload page.
11. Use commit message: `Publish Step 12A community review snapshot`.
12. Commit the files.

GitHub's browser upload has practical file-count and size limits. If it refuses the complete tree, use GitHub Desktop instead.

## GitHub Desktop method

1. Install GitHub Desktop from GitHub's official site.
2. Sign in.
3. Choose **File → Add local repository**.
4. Select the extracted project folder.
5. If prompted, choose **create a repository here**.
6. Set the name to `restim-vector` and retain the existing files.
7. Commit with: `Publish Step 12A community review snapshot`.
8. Choose **Publish repository**.
9. Confirm whether the repository should be public or private.

## Before announcing it

- verify the repository opens with this README;
- confirm no personal paths, logs or private files are present;
- run `run_tests.bat` once from the uploaded snapshot;
- create a GitHub Release tagged `step12a-community-review`;
- attach the source ZIP and its SHA-256 file;
- paste `COMMUNITY_ANNOUNCEMENT.md` into the release description or community post;
- enable Issues for structured feedback.

## Suggested first release title

`Step 12A — Community Review Snapshot`
