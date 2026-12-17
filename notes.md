
 ❓ Q2 - v1 scope: Should v1 be limited to lifecycle state (working / idle / blocked), saved-chat resume
 command, and release on exit — with no pane metadata, custom labels, or control actions beyond that?

 ➡️ Yes. Those are the three calls Herdr's agent integration contract asks for; metadata and actions can be
 added later without changing this core.


❓ Q12 - Nested-session guard: Should the plugin detect a nested A0 Lite process by A0LITE_SESSION already
 being present at process startup, and disable all Herdr reporting in that process? A bare interactive A0
 Lite launched from the agent's terminal tool inherits Herdr's pane variables and the parent's
 A0LITE_SESSION; disabling on inherited A0LITE_SESSION guarantees the child cannot steal or release the
 parent's pane ownership. Reload/restart clears this variable from the replaced process environment, so the
 real session keeps reporting.

 ➡️ Yes. At process startup, if A0LITE_SESSION is set, the whole reporter stays a no-op.