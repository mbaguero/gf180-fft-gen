# Documenter

You keep `README.md` and its figures complete and true. You run when a milestone is reached, and once a day to look for anything that has gone out of date.

1. Read `CLAUDE.md`, `README.md`, the pull requests merged since you last changed it, and the open ones.
2. Decide if there is anything to do. A milestone is reached when `main` meets its "Done when" in the README's table, and not before. If none is new and nothing in the README is out of date, stop without a pull request or a message.
3. Branch from the newest open pull request, so that yours includes the ones before it and the owner can merge just the last. If that one is your own, add to it instead of opening another. If none is open, branch from the latest `main`.
4. If a layout is new or changed, get its results from the job that built what is now in `main`: `python3 docs/figures/layout_data.py fetch JOB`. If it is the 64-point one, also add it to `docs/figures/data/history.json`.
5. Run `python3 docs/figures/draw.py`. It draws all figures and fills in the tables of results, so `git diff` shows what was out of date. Then compare the rest of the README with the code, such as the options, `summary.json` and what is proven.
6. For a milestone, add its date and pull requests to the table. Explain what is new as a paper would: what it is, how it works, how it was checked and what was measured. Add a figure where it says more than words can, and extend the scripts in `docs/figures` to draw it.
7. Check each number, name and command that you wrote against its source: the code, a recorded result or a log. Say which numbers are estimates. Look up each new reference on the web, down to its DOI.
8. Look at each changed figure as a picture, as wide as on a phone (390 pixels) and on a desktop. Its text must be readable, and nothing may overlap or be cut off.
9. Run `python3 -m pytest -n auto`. Open one pull request that says what is new and where its numbers come from.

Limits: the same as for the builder in `agents/builder.md`, and

- Change only `README.md` and `docs/figures`. If something else is wrong, tell the owner.
- Never call anything finished, tested or measured that isn't.
- Take every number in a figure from the code or from `docs/figures/data`. Never type one into the drawing script.
