# SecureFix quick start

Try a verified JavaScript repair with
`.venv/bin/python -m scripts.github_demo --local --browser --open`.
See [CI monitoring and Playwright](CI.md) for the GitHub Action and browser tests.
Scans use deterministic rules by default. Pass `--ai-fallback` to the CLI scan
or set `SECUREFIX_AI_MODE=fallback` on the worker to opt in to model calls.

Run `.venv/bin/python -m scripts.github_demo --local --open` or double-click
**Start SecureFix.command** on macOS. This demo works without Docker or GitHub.
For production settings, trusted worker publishing, migrations and pilot checks,
follow [DEPLOYMENT.md](DEPLOYMENT.md). The PAT workflow below is local only.

<div align="center">

# 🪐 ORBIT ’26

### Organised by NUCLEUS Club

**St Joseph Engineering College, Mangaluru**

![Hackathon](https://img.shields.io/badge/ORBIT-2026-CCFF00?style=for-the-badge)
![Duration](https://img.shields.io/badge/Duration-65%20Hours-blue?style=for-the-badge)
![Organiser](https://img.shields.io/badge/Organiser-NUCLEUS%20Club-07163D?style=for-the-badge)

### Innovate. Build. Collaborate. Create Impact.

</div>

---

## About ORBIT ’26

Welcome to **ORBIT ’26**, a hackathon organised exclusively for NUCLEUS Club members.

The objective of this hackathon is to provide participants with practical exposure to the hackathon environment, encourage innovative thinking, strengthen technical skills and help participants prepare for future national and international hackathons.

Throughout this event, participants will experience the complete hackathon journey, including problem identification, ideation, development, mentoring, project submission and presentation before judges.

This repository will serve as the official starting point for every participating team.

---

## Objectives

- Understand how real-world hackathons are conducted.
- Develop innovative solutions to real-world problems.
- Gain practical experience in collaborative development.
- Learn Git and GitHub workflows.
- Improve problem-solving and technical implementation skills.
- Understand the importance of mentoring and feedback.
- Develop project presentation and pitching skills.
- Prepare for future competitive hackathons.

---

## Event Details

| Details | Information |
|---------|-------------|
| Event Name | ORBIT ’26 |
| Organised By | NUCLEUS Club |
| In Association With | ICBS Department |
| Kickoff | 19 December 2026, 10:00 PM |
| Submission Deadline | 22 December 2026, 3:00 PM |
| Development Duration | 65 Hours |
| Hackathon Day | 22 December 2026 |
| Venue | Spoorthi Hall, AB 3 Block, 6th Floor |
| Mode | Remote + On-site |
| Time Zone | IST |

---

## Event Timeline

### 19 December 2026 — Remote Kickoff

| Time | Activity |
|------|----------|
| 10:00 PM | Official hackathon kickoff |
| 10:00 PM onwards | Ideation, planning and remote development |

### 20–21 December 2026 — Remote Development

Teams can continue working remotely on:

- Problem analysis and research
- Solution design
- Architecture planning
- Frontend and backend development
- Feature implementation
- Testing and debugging
- Documentation

### 22 December 2026 — Hackathon Day

| Time | Activity |
|------|----------|
| 9:00 AM | On-site hackathon begins |
| 10:30 AM | Mentoring round begins |
| 1:00 PM – 2:00 PM | Lunch break |
| 2:00 PM | Development resumes |
| 2:15 PM | Submission form opens |
| 3:00 PM | Final submission deadline |
| 3:00 PM – 4:15 PM | Project pitching and evaluation |
| 4:30 PM | Winner announcement and prize distribution |
| 5:00 PM | Event concludes |

> [!IMPORTANT]
> All participants must be present at Spoorthi Hall on 22 December 2026 by 9:00 AM.
>
> Complete your project, push your final code and submit the form before 3:00 PM IST.

---

# 💻 Getting Started with GitHub

Every participating team should fork this repository, clone it onto their local system and continue developing their project inside the cloned repository.

We recommend maintaining **one shared fork per team**.

## 📖 Table of Contents

- [Prerequisites](#prerequisites)
- [Step 1 — Fork the repository](#step-1--fork-the-repository)
- [Step 2 — Add team members](#step-2--add-team-members)
- [Step 3 — Clone the repository](#step-3--clone-the-repository)
- [Step 4 — Start a new project](#step-4--start-a-new-project)
- [Step 5 — Transfer an existing project](#step-5--transfer-an-existing-project)
- [Step 6 — Commit and push changes](#step-6--commit-and-push-changes)
- [Step 7 — Collaborate with teammates](#step-7--collaborate-with-teammates)
- [Project Submission](#project-submission)
- [Evaluation Criteria](#evaluation-criteria)

---

## Prerequisites

Before starting, make sure you have the following:

| Requirement | Download or Access |
|-------------|--------------------|
| GitHub Account | [GitHub](https://github.com/) |
| Git | [Download Git](https://git-scm.com/downloads) |
| VS Code or preferred editor | [Download VS Code](https://code.visualstudio.com/) |
| Required development tools | Based on your technology stack |

### Verify Git installation

Open your terminal, Git Bash or PowerShell and run:

```bash
git --version
```

If Git is installed correctly, you will see an output similar to:

```text
git version 2.50.0
```

---

## Step 1 — Fork the repository

### What is a fork?

A fork creates a copy of an existing GitHub repository under your own GitHub account.

It allows your team to develop and manage your project independently while maintaining a connection to the original repository.

### How to fork

1. Log in to your GitHub account.
2. Open the official ORBIT ’26 GitHub repository shared by the organisers.
3. Click the **Fork** button in the top-right corner.
4. Select **Create a new fork** if prompted.
5. Select your GitHub account as the owner.
6. Keep the suggested repository name or choose a suitable team repository name.
7. Click **Create fork**.
8. Wait for GitHub to complete the process.

Your forked repository will have a URL similar to:

```text
https://github.com/your-username/ORBIT-26
```

### Verify your fork

Check that:

- Your GitHub username appears as the repository owner.
- The repository displays **forked from** the original ORBIT repository.
- The original repository files are available.

> [!IMPORTANT]
> Only one team member needs to create the team fork. The remaining members can collaborate through the same repository.

---

## Step 2 — Add team members

The owner of the forked repository should invite the remaining team members as collaborators.

### Procedure

1. Open your forked repository.
2. Navigate to **Settings**.
3. Select **Collaborators** under the Access section.
4. Click **Add people**.
5. Enter your teammate's GitHub username.
6. Select the correct GitHub account.
7. Send the invitation.
8. Repeat the process for all team members.

Each team member should accept the invitation through their GitHub notifications or email.

Once accepted, team members can contribute to the shared repository.

---

## Step 3 — Clone the repository

### What is cloning?

Cloning downloads a working copy of your GitHub repository onto your laptop so that you can develop and test your project locally.

### 3.1 Copy the repository URL

1. Open your team's forked repository.
2. Click the green **Code** button.
3. Select **HTTPS**.
4. Copy the repository URL.

Example:

```text
https://github.com/your-username/ORBIT-26.git
```

### 3.2 Open your terminal

Open Terminal, Git Bash or PowerShell in the location where you want to store your project.

If you already have an existing project, open the terminal outside that project folder.

### 3.3 Clone the repository

Replace the example URL with your team's actual forked repository URL.

```bash
git clone https://github.com/your-username/ORBIT-26.git orbit-team
```

### 3.4 Navigate into the cloned repository

```bash
cd orbit-team
```

### 3.5 Verify the remote repository

```bash
git remote -v
```

Expected output:

```text
origin  https://github.com/your-username/ORBIT-26.git (fetch)
origin  https://github.com/your-username/ORBIT-26.git (push)
```

Ensure that the URL belongs to your team's fork.

### 3.6 Check your current branch

```bash
git branch --show-current
```

The following examples assume that your default branch is named `main`.

If your repository uses a different default branch, replace `main` with that branch name.

### 3.7 Open the project in VS Code

```bash
code .
```

Alternatively, open VS Code and select:

**File → Open Folder → orbit-team**

### 3.8 Configure Git identity

If you are using Git for the first time, configure your name and email.

```bash
git config user.name "Your Name"
git config user.email "your-email@example.com"
```

Replace the example values with your own GitHub identity.

> [!NOTE]
> If you are starting a new project, continue with Step 4.
>
> If you have already started development, proceed directly to Step 5.

---

## Step 4 — Start a new project

This section is for teams that have not started developing their project.

### 4.1 Create your project folder

Inside the cloned repository, run:

```bash
mkdir project
cd project
```

### 4.2 Start developing

You are free to use any suitable technology stack based on your solution.

Some examples include:

- React
- Next.js
- HTML, CSS and JavaScript
- Python
- Flask or Django
- Node.js
- Java
- Flutter
- Machine Learning
- Artificial Intelligence
- Internet of Things
- Cloud Technologies

### 4.3 Recommended project structure

Your repository can be organised as follows:

```text
orbit-team/
│
├── README.md
│
└── project/
    ├── frontend/
    ├── backend/
    ├── database/
    ├── assets/
    ├── docs/
    ├── tests/
    ├── .gitignore
    ├── .env.example
    └── README.md
```

You can modify this structure according to your project's requirements.

> [!TIP]
> The cloned repository already contains Git configuration. You do not need to run `git init` again or create another Git repository inside it.

After setting up your project, return to the repository root.

```bash
cd ..
```

Continue to Step 6.

---

## Step 5 — Transfer an existing project

This section is for participants who have already started developing their project before receiving the official GitHub repository.

You can safely transfer your existing project into the forked repository and continue development without starting from scratch.

### 5.1 Create a backup

Before transferring any files:

- Save all your current work.
- Stop any running development servers.
- Create a complete backup of your existing project.
- Include hidden files in your private backup.
- Keep the original project folder untouched.

> [!WARNING]
> Always copy your project files first. Avoid cutting, deleting or overwriting your original project until the transferred version has been verified.

### 5.2 Clone the official forked repository

Complete Steps 1, 2 and 3.

You should now have two separate folders on your laptop.

```text
Projects/
│
├── My-Existing-Project/
│
└── orbit-team/
```

### 5.3 Create a project folder

Inside the newly cloned repository, create a folder named `project`.

```bash
cd orbit-team
mkdir project
```

If your terminal is already inside `orbit-team`, only run `mkdir project`.

If the destination folder already contains files, compare them before copying anything.

### 5.4 Enable hidden files

Some important configuration files are hidden by default.

#### Windows

Open File Explorer and select:

**View → Show → Hidden items**

#### Linux

Press:

```text
Ctrl + H
```

#### macOS

Press:

```text
Command + Shift + .
```

### 5.5 Copy your existing project files

Open your existing project folder and copy the required files and folders into the newly created `project` folder.

### Files and folders to copy

| File or Folder | Purpose |
|----------------|---------|
| `src/` | Application source code |
| `public/` | Public assets |
| `frontend/` | Frontend application |
| `backend/` | Backend application |
| `assets/` | Images and resources |
| `components/` | Application components |
| `package.json` | Node.js dependencies |
| `package-lock.json` | Dependency versions |
| `requirements.txt` | Python dependencies |
| `.gitignore` | Git ignore rules |
| `.env.example` | Environment variable template without secrets |
| `README.md` | Existing project documentation |
| Configuration files | Required application configuration |
| Database migrations | Database structure and setup |
| Other source files | Files required to run your project |

### ❌ Files and folders to exclude

| File or Folder | Reason |
|----------------|--------|
| `.git/` | Contains the old repository's Git history and configuration |
| `node_modules/` | Can be regenerated by installing dependencies |
| `.env` | May contain confidential credentials |
| `.env.local` | May contain private configuration |
| `venv/` | Python virtual environment |
| `.venv/` | Python virtual environment |
| `__pycache__/` | Generated Python cache |
| `.next/` | Generated Next.js files |
| `.cache/` | Temporary cache files |
| Private keys | Sensitive credentials |
| Access tokens | Sensitive authentication information |
| Personal database dumps | May contain confidential information |

> [!CAUTION]
> Never copy the old `.git` folder into the cloned repository.
>
> Keep the new repository's original `.git` folder intact.
>
> Check for nested `.git` folders inside frontend and backend directories as well.

### 5.6 Verify your folder structure

#### Before transferring

```text
My-Existing-Project/
├── src/
├── public/
├── backend/
├── package.json
├── package-lock.json
├── .gitignore
├── .env
└── .git/
```

#### After transferring

```text
orbit-team/
├── .git/
├── README.md
│
└── project/
    ├── src/
    ├── public/
    ├── backend/
    ├── package.json
    ├── package-lock.json
    ├── .gitignore
    └── README.md
```

Your existing source code is now inside the official forked repository.

This method transfers your current project files, including saved changes that have not yet been committed. Previous commits and branches remain safely available in your original repository.

### 5.7 Reinstall dependencies

Open the terminal inside the new project folder.

```bash
cd project
```

#### For Node.js, React or Next.js projects

```bash
npm install
npm run dev
```

Use the appropriate start command defined in your `package.json`.

#### For Python projects

Create a new virtual environment.

```bash
python -m venv .venv
```

Activate the environment.

**Windows PowerShell**

```powershell
.\\.venv\\Scripts\\Activate.ps1
```

**Linux / macOS using Bash or Zsh**

```bash
source .venv/bin/activate
```

Install dependencies.

```bash
python -m pip install -r requirements.txt
```

Run your application using its usual startup command.

### 5.8 Restore environment variables

If your project requires environment variables, recreate the `.env` file locally using your private configuration.

Example `.env.example`:

```env
DATABASE_URL=
API_KEY=
SECRET_KEY=
PORT=
```

Include only variable names and safe example values in `.env.example`.

Never upload real API keys, passwords or database credentials to GitHub.

### 5.9 Test your transferred project

Before proceeding, verify that:

- [ ] All required source files are available.
- [ ] Dependencies are installed.
- [ ] Frontend is working.
- [ ] Backend is working.
- [ ] Database connections are functioning.
- [ ] Environment variables are configured locally.
- [ ] Images and assets are loading.
- [ ] Existing features are functioning correctly.
- [ ] The original project backup is safe.

Once everything is working, continue development inside the new repository.

Return to the repository root.

```bash
cd ..
```

---

## Step 6 — Commit and push changes

### 6.1 Configure `.gitignore`

Create or update the `.gitignore` file inside your `project` folder.

Keep your existing ignore rules and add the relevant entries below.

```gitignore
# Dependencies
node_modules/
venv/
.venv/

# Environment variables
.env
.env.*
!.env.example

# Python cache
__pycache__/
*.pyc

# Generated build files
dist/
build/
.next/

# Logs
*.log

# Operating system files
.DS_Store
Thumbs.db

# Private keys
*.pem
*.key

# Cache
.cache/
```

Only ignore generated folders when they can be recreated from your source code.

### 6.2 Check repository status

```bash
git status
```

This command displays newly created, modified and deleted files.

### 6.3 Stage your project files

Run the following command from the `orbit-team` repository root.

```bash
git add -- project/
```

### 6.4 Review staged changes

```bash
git diff --cached --name-status
git diff --cached
```

Review all files before committing.

If you accidentally staged a confidential file, unstage it using:

```bash
git restore --staged -- project/path/to/file
```

Replace the example path with the actual file path.

Add the file to `.gitignore` and review your changes again.

### 6.5 Commit your changes

```bash
git commit -m "Initial project setup for ORBIT 26"
```

### 6.6 Push your changes

```bash
git push -u origin HEAD
```

Complete GitHub authentication if prompted.

### 6.7 Verify your upload

```bash
git status
```

Open your forked repository on GitHub and refresh the page.

Verify that:

- Your project folder is visible.
- All required source files are available.
- Your latest commit is displayed.
- No confidential information has been uploaded.
- A teammate can clone and run the project.

🎉 Your project is now successfully uploaded to GitHub!

---

## Step 7 — Collaborate with teammates

GitHub allows multiple team members to work on the same project simultaneously.

We recommend using separate branches for different features.

### 7.1 Clone the shared repository

Every team member should clone the same team fork after accepting the collaborator invitation.

```bash
git clone https://github.com/team-owner/ORBIT-26.git orbit-team
cd orbit-team
```

Replace the example URL with your team's actual repository URL.

### 7.2 Get the latest changes

Before starting a new task, commit any unfinished work and update your local default branch.

```bash
git switch main
git pull --ff-only origin main
```

### 7.3 Create a new branch

```bash
git switch -c feature/login-page
```

Example branch names:

```text
feature/frontend
feature/backend
feature/database
feature/authentication
feature/dashboard
feature/ai-model
fix/login-error
```

Each team member can work on their assigned feature independently.

### 7.4 Save and push your work

```bash
git status
git add -- project/
git diff --cached
git commit -m "Implemented login page"
git push -u origin HEAD
```

### 7.5 Create a pull request

1. Open your team's GitHub repository.
2. Navigate to **Pull requests**.
3. Click **New pull request**.
4. Select your team's fork as the base repository.
5. Select `main` as the base branch.
6. Select your feature branch as the compare branch.
7. Review the changes.
8. Click **Create pull request**.
9. Ask a teammate to review and test your changes.
10. Merge the pull request after verification.

> [!IMPORTANT]
> Ensure that the pull request targets your team's fork. GitHub may automatically suggest the organisers' original repository.

### 7.6 Continue development

After merging changes, update your local repository.

```bash
git switch main
git pull --ff-only origin main
```

Create a new branch for your next feature.

---

## Basic Git Commands

| Command | Purpose |
|---------|---------|
| `git clone <url>` | Download a repository |
| `git status` | Check current changes |
| `git add <file>` | Stage a specific file |
| `git add -- project/` | Stage project changes |
| `git commit -m "message"` | Save a snapshot locally |
| `git push` | Upload commits to GitHub |
| `git pull` | Download and integrate remote changes |
| `git branch` | List available local branches |
| `git switch main` | Switch to the main branch |
| `git switch -c branch-name` | Create and switch to a new branch |
| `git remote -v` | Check connected remote repositories |
| `git log --oneline` | View commit history |
| `git diff` | View unstaged changes |
| `git diff --cached` | Review staged changes |

---

## Common Errors and Solutions

<details>
<summary><b>Git is not recognised</b></summary>

Install Git from https://git-scm.com/downloads and restart your terminal.

Verify the installation.

```bash
git --version
```

</details>

<details>
<summary><b>Permission denied or Error 403</b></summary>

Check whether:

- You have accepted the collaborator invitation.
- You are signed in to the correct GitHub account.
- You have cloned your team's fork.

Verify the remote URL.

```bash
git remote -v
```

</details>

<details>
<summary><b>Accidentally cloned the original repository</b></summary>

First, create your team's fork.

Verify your existing remote.

```bash
git remote -v
```

Update the remote to point to your team's fork.

```bash
git remote set-url origin https://github.com/team-owner/ORBIT-26.git
```

Replace the example URL with your actual fork URL.

Verify again.

```bash
git remote -v
```

</details>

<details>
<summary><b>Push rejected because the remote repository has new changes</b></summary>

Check your current status and download the latest remote information.

```bash
git status
git fetch origin
```

If you are on the main branch and have no conflicting local commits, run:

```bash
git pull --ff-only origin main
```

If Git reports conflicting or diverging changes, coordinate with your teammates before continuing.

Avoid force-pushing over another member's work.

</details>

<details>
<summary><b>Warning — Adding embedded Git repository</b></summary>

This usually happens when an existing project contains another `.git` folder.

Stop before committing.

1. Back up the affected project folder.
2. Unstage the affected folder.
3. Recopy its source files without the nested `.git` folder.
4. Keep the main cloned repository's `.git` folder intact.
5. Stage and review the files again.

Example command:

```bash
git restore --staged -- project/subfolder
```

Replace the example path with the affected folder's actual path.

</details>

---

#  Mentoring Round

The mentoring round begins at **10:30 AM on 22 December 2026**.

Teams should be prepared to explain:

- The selected problem statement.
- Target users and their challenges.
- Proposed solution.
- Technology stack.
- System architecture.
- Current development progress.
- Challenges faced during implementation.
- Areas where guidance is required.

### After mentoring

Teams are encouraged to:

1. Record the feedback received.
2. Identify areas for improvement.
3. Implement relevant suggestions.
4. Test the updated features.
5. Commit and push the improvements.
6. Demonstrate the improvements during final evaluation.

> [!IMPORTANT]
> Improvement after the mentoring session carries **10 marks** in the final evaluation.

---

# Project Submission

The official submission form will be shared at **2:15 PM on 22 December 2026**.

All teams must complete their submission by **3:00 PM IST**.

## Required Submission Details

| Submission Item | Requirement |
|-----------------|-------------|
| Team Name | Mandatory |
| Team Member Details | Mandatory |
| GitHub Repository Link | Mandatory |
| Project Explanation Video — Google Drive Link | Mandatory |
| Project Presentation — PPT | Mandatory |
| Deployment Link | Optional |

### GitHub Repository

The submitted repository should contain:

- Complete project source code.
- Required dependency files.
- Installation instructions.
- Project documentation.
- Instructions to run the application.
- Updated working version of the project.

Submit the URL of your team's forked repository.

### Project Explanation Video

The video should demonstrate:

- Problem statement.
- Proposed solution.
- Application workflow.
- Major features.
- Working prototype.
- Real-world applications.

Upload the video to Google Drive and ensure that the judges have permission to view it.

### Project Presentation

The presentation should cover:

1. **Problem Statement**
   - What problem are you solving?
   - Who is affected by the problem?

2. **Solution Description**
   - How does your solution address the problem?
   - What are its key features?

3. **Technology Stack**
   - Technologies, frameworks and tools used.
   - Reasons for selecting them.

4. **System Architecture**
   - Architecture diagram.
   - Component interaction and data flow.

5. **Business Impact**
   - Target users and potential beneficiaries.
   - Real-world value and measurable benefits.

6. **Scalability**
   - Ability to support additional users.
   - Future expansion and improvements.

7. **Availability and Viability**
   - Reliability and accessibility.
   - Implementation feasibility.
   - Operational requirements and sustainability.

---

# Evaluation Criteria

Projects will be evaluated out of **100 marks**.

| No. | Evaluation Criteria | Marks |
|:---:|---------------------|:-----:|
| 1 | Innovation and Creativity | 20 |
| 2 | Technical Implementation | 15 |
| 3 | Problem Understanding | 10 |
| 4 | Real-World Implementation | 10 |
| 5 | Improvement After Mentoring | 10 |
| 6 | Feasibility and Scalability | 10 |
| 7 | Team Collaboration | 10 |
| 8 | UI/UX and Design | 5 |
| 9 | Presentation and Demo | 10 |
| | **Total** | **100** |

---

## 📝 Recommended Project README Template

Each team is encouraged to maintain a separate project README inside the `project/` directory.

You can use the following template:

```markdown
# Project Name

## Team Name

## Team Members

| Name | GitHub Username | Contribution |
|------|-----------------|--------------|
| Member 1 | @username | Contribution |
| Member 2 | @username | Contribution |
| Member 3 | @username | Contribution |
| Member 4 | @username | Contribution |

## Problem Statement

Describe the problem and its importance.

## Proposed Solution

Explain how your project solves the problem.

## Key Features

- Feature 1
- Feature 2
- Feature 3

## Technology Stack

- Frontend:
- Backend:
- Database:
- Additional Tools:

## System Architecture

Describe the architecture and include a diagram.

## Installation and Setup

Provide step-by-step instructions to install dependencies
and run the project locally.

## Environment Variables

List required environment variable names without exposing
actual credentials.

## Mentoring Feedback

Describe the feedback received during mentoring.

## Improvements After Mentoring

Explain the changes implemented after the mentoring round.

## Business Impact

Describe the real-world value of your solution.

## Scalability and Future Scope

Explain how the project can grow in the future.

## Demo Video

Add your Google Drive video link.

## Deployment

Add your deployment link, if available.
```

---

# Final Submission Checklist

Before submitting your project, ensure that:

- [ ] The official repository has been forked.
- [ ] All team members have joined the shared repository.
- [ ] The complete source code has been uploaded.
- [ ] All final changes have been committed and pushed.
- [ ] All required feature branches have been merged.
- [ ] The project runs successfully from a fresh clone.
- [ ] No passwords, API keys or private credentials are exposed.
- [ ] Project documentation is complete.
- [ ] Installation instructions are available.
- [ ] Mentoring improvements have been implemented and documented.
- [ ] The project presentation is ready.
- [ ] The project explanation video has been uploaded.
- [ ] All submitted links are accessible to the judges.
- [ ] The submission form has been completed before 3:00 PM.

---

##  Important Guidelines

- Maintain regular commits throughout the hackathon.
- Use meaningful commit messages.
- Encourage active participation from every team member.
- Maintain a clean and organised codebase.
- Respect the intellectual property of others.
- Acknowledge external resources, libraries and tools used.
- Keep backups of your important work.
- Never expose confidential credentials in a public repository.
- Communicate with your teammates before making major changes.
- Reach out to the organising team whenever assistance is required.

---

<div align="center">

## Let Your Ideas Enter ORBIT!

Challenge yourself, explore new technologies, learn from your teammates
and build something meaningful.

### Happy Building! 🚀

**ORBIT ’26**

Organised by **NUCLEUS Club**

In Association with **ICBS Department**

**St Joseph Engineering College, Mangaluru**

</div>

## Local GitHub pull requests

Each configured project publishes one PR per verified low-severity fix.
Medium fixes wait for a lead or senior to approve in the bug dashboard.
High severity stays manual. Severity is the existing model rating, not a
separate difficulty estimate. The scanner can still propose high-severity
diffs locally. GitHub handles final review and merging.

From the Orbit root, add the PR tracking table once to an existing database
without resetting its data, using the migration tools:

```sh
.venv/bin/python -m pip install -r requirements-production.txt
.venv/bin/python -m alembic upgrade head
```

On the API server install Git and configure the target using the numeric
project ID from /projects/<id>. For example, project 1 could use
`SECUREFIX_GITHUB_1=team/shop:main`. Supply `SECUREFIX_GITHUB_TOKEN` through
server secrets with Contents and Pull requests read/write access limited to
the target repository. Restart the server. Leave the target unset to disable.
Use a private SESSION_SECRET and trusted scanner credentials. Anyone holding
the project upload token can submit a report claiming verification and trigger
branch creation. Keep publishing credentials separate from scanned code.
Require lead review and CI in GitHub branch rules. No automatic merge occurs.

Run the usual CLI scan against a clean Git root at the configured remote
branch tip. An untracked fix.md from a prior scan is allowed. Local-only,
metadata-only and unverified scans cannot publish. Only modifications to
existing regular Python source files are supported. The publisher uses a
temporary bare Git repository and pushes to securefix/<patch-fingerprint>.

Refresh the bug page for the PR link or publication error. Leads and seniors
can retry interrupted jobs there. Rescan if the base moved. Retries reuse
the same branch and look for an existing PR, including closed PRs. A failed
GitHub request can leave a branch behind. Rejecting a published fix does
not close its PR. Close it in GitHub.

### Try a real pull request with an isolated demo

1. Create a **new empty private repository** at https://github.com/new. Leave README, license and .gitignore unchecked. Use an account where you can push branches and open pull requests.
2. Open https://github.com/settings/personal-access-tokens/new. Choose the repository owner, a short expiration and only the new repository. Grant **Contents** and **Pull requests** read and write. Keep the token in a password manager.
3. From the Orbit root, run the following with your own owner and repository name.

```sh
.venv/bin/python -m scripts.github_demo OWNER/securefix-demo
```

The demo runs a failing test, uses a fixed low-severity proposal and runs the
test again on a copy. After verification, confirm the target and paste the
token at the hidden terminal prompt. The script checks for an empty remote,
pushes the failing fixture to main, submits a report to the local API and
opens a real PR. The demo uses a temporary database and a one-time server
session. It leaves your SecureFix database and CLI login alone.

Open the printed local URL and sign in with the temporary credentials shown
in the terminal. Select Cart demo, check the connection, and open the PR.
In Files changed, only cart.py should change from addition to multiplication.
The failing test stays unchanged. GitHub keeps the repo and PR after Ctrl+C.
Revoke the token when finished. Close the PR or remove the disposable repo
yourself if desired.

Each run requires a fresh empty repo and a token with access to that repo.
Use --mode medium to test approval from the bug page, --mode high to check
manual handling, or --mode ai to call your configured model using local.env
(LLM_API_KEY and provider settings). AI severity and verification can vary.
The first three modes exercise real tests and Git with a deterministic fix.

For a regular server started from the Orbit root, apply the table migration
above if upgrading, then use a separate terminal from the scanner. For bash:

```bash
export SECUREFIX_GITHUB_1=OWNER/REPO:main
read -rsp 'GitHub token: ' SECUREFIX_GITHUB_TOKEN
echo
export SECUREFIX_GITHUB_TOKEN
.venv/bin/python -m uvicorn server.main:app --host 127.0.0.1
```

Use a private SESSION_SECRET. Sign in as lead or senior, open the project
and choose Check connection. In the scanner terminal, use the SecureFix
project upload token for CLI login, then run
`.venv/bin/python -m cli.main scan /path/to/clean/checkout`. Never put the
GitHub token in the scanned repository, CLI login, or test environment.
