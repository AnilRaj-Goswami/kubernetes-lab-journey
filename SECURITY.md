# Security

Use this project on dedicated disposable lab guests. Keep the runner, real inventory, SSH keys and deployment logs in a separate private environment. Only trusted administrators should be able to change workflows or inventory. The runner can access every node with sudo.

The public workflow tests the example inventory on GitHub-hosted runners. The deployment template is inactive until copied into a private repository. Keep host key verification enabled. Remove optional password bootstrap secrets once SSH key access works.

Before publishing a copy, inspect all branches, tags, previous commits, issues, logs and artifacts. Revoke exposed credentials immediately. Deleting a file from the latest commit does not erase earlier copies.

Report suspected vulnerabilities privately through GitHub private vulnerability reporting if available. Do not post credentials, kubeconfigs or unredacted logs in issues.
