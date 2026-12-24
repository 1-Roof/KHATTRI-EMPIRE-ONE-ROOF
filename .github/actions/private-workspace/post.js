const { execFileSync } = require("child_process");
const { join } = require("path");

if (process.env.STATE_loaded === "1") {
  execFileSync("python3", ["-B", join(process.env.RUNNER_TEMP, "private-workspace.py"), "save"], { stdio: "inherit" });
}
