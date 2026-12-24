const { execFileSync } = require("child_process");
const { appendFileSync, copyFileSync } = require("fs");
const { join } = require("path");

const mode = process.env.INPUT_MODE || "load";
// Loading replaces the workspace, so the copy that saves later lives outside it.
const program = join(process.env.RUNNER_TEMP, "private-workspace.py");
copyFileSync(join(__dirname, "workspace.py"), program);
execFileSync("python3", ["-B", program, mode], { stdio: "inherit" });
if (mode === "load") appendFileSync(process.env.GITHUB_STATE, "loaded=1\n");
