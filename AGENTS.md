# Project conventions

- Keep code, comments, documentation, and user-facing project text in English.
- Paths (`navigable_area`) default to `traversability: traversable` (the schema equivalent of true), including detection proposals and accepted proposals.
- Automatically simplify detection contours with a fixed 0.50 m boundary tolerance; keep this as a default without extra UI controls.

Field outlines also use a fixed 2 m detail scale to remove small notches and spurs,
with at most 3% area change before final simplification. The editor offers a single
"Simplify outline" action for existing polygons, with Undo support.

Shared boundaries between touching work areas (including orchards) are simplified
together with a fixed 0.50 m scale. Both sides are updated in one undoable edit,
without changing their combined footprint. Obstacles and paths stay protected.

Repeated clicks on "Simplify outline" try stronger defaults (0.5, 1, 1.5,
then 2 m), skipping levels that remove no vertices. The level is saved per polygon
and restored by Undo/Redo. The automatic detection default remains 0.5 m.

- Detection defaults to a 1.5 m exterior smoothing radius to remove small notches
  and spikes before field partitioning; keep paths, obstacles, and holes protected.
