Some general guidelines:
- This is a personal project with one author. Do not go overboard on project management discipline more suitable for large, shared, or commercial projects
- This is meant to be a rapidly evolving project, it is okay to warn about breaking backward compatibility, but don't invest huge effort here.
- Please conserve frontier model tokens if there is little impact on the project. For example, rather than running a long duration python program with periodic polling, prefer to let the user run it from command line and build some periodic status output or logging function into the program. 
- Keep track of the project in a high level README.md file
- Keep a running log of architectural changes and reasons behind them in a PROJECTLOG.md file with appended updates.
- If a prompt includes "DNI", that means do not implement. Do not mutate any files as a result of the prompt (this is essentially planning mode, just conversation).