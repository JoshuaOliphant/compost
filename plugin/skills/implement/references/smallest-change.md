# The smallest complete change

Step 7 of the [build steps](build-steps.md). Before adding production code, take the first rung that fully works:

1. **Does it need to exist?** Leave out options, flags and flexibility no acceptance criterion asks
   for, and name what you left out in the issue comment.
2. **Is it already in this codebase?** A helper, component, service or pattern. Use it the way the
   code around it does.
3. **Does the standard library or the platform do it?** Use that, unless the project has its own
   version; the house one wins.
4. **Does an installed dependency do it?** Use it. Never add a dependency for a few lines.
5. **Is it one line a reader gets at a glance?** Write the line.
6. **Otherwise** write the least code that works.

Small is about the solution, never the reach of the change. Every caller, test, fixture and
config entry the change breaks is part of it. For a bug fix, find every caller of the function
before editing and fix the cause once, in the shared code.

What the ladder never cuts: validation at a trust boundary, error handling that prevents data
loss, security, accessibility, and anything the issue asks for. Code that moves keeps its
error handling and validation. Between two options of the same size, take the one that is right
on the edge cases.

A shortcut with a known limit gets a one-line comment saying the limit and when to replace it.
