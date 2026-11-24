# Development workflow

The repository is private and licensing is undecided. Do not publish or redistribute without owner approval.

## Switch computers safely
Install Git and an editor such as VS Code. Clone once using your own GitHub credentials:
```sh
git clone https://github.com/HecklesDev/printhoarder.git
cd printhoarder
```
Before work, run git status and git pull --ff-only on the intended branch. Create a focused branch for new work (git switch -c feature/short-name). On a new computer, fetch and switch to the same branch. Before leaving a machine, review git status and git diff, stage only intended files, commit (including incomplete work on a feature branch if necessary), and push with git push -u origin HEAD. Never commit secrets or private models. Open a pull request when ready; keep main usable. Avoid editing the same branch simultaneously on multiple machines.

Read AGENTS.md and PROJECT_STATUS.md at the start. Update project status and changelog at the end. Add tests for file safety and persistence; report actual test outcomes. Use synthetic/licensed fixtures only. Keep platform-specific assumptions documented. Do not claim platform support without testing.
