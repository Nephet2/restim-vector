# Project Gwendolyn — Live Voice Step 3

The Vector operator page is streamlined.

- The legacy embedded Gwendolyn control panel is no longer visible on Vector.
- The separate Gwendolyn Live tab is now the user-facing AI interface.
- The Vector header retains the AI activity indicator and Gwendolyn Live button.
- Manual texture scenes remain independently collapsible.
- Signal controls, local Hard Neutral and Resume remain on Vector.

For regression safety, the old embedded control elements remain hidden in the
page rather than being deleted from the application in this step. This keeps
the established JavaScript and local endpoints intact while removing the
visual clutter. A later cleanup release can remove the dormant legacy code
after the streamlined layout has been proven on Windows.
