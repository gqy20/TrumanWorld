# Product

## Register

product

## Users and purpose

Researchers, storytellers and product teams use the director console to follow residents over time. A director can close a café and observe how residents react. Residents choose their own actions.

## Interface decisions

- Keep the town visible. Open details on selection and collapse controls during observation.
- Label live state, recent events and replay separately. Show when an intervention was requested and when it took effect.
- Link an action to its cause only when the event record supports that link.
- Use short, neutral labels. Avoid permanent overlays, nested panels, scoreboards and controls that imply direct ownership of a resident.

## Accessibility & Inclusion

Use WCAG AA contrast as the implementation baseline. Preserve keyboard access, visible focus,
semantic labels, and readable status text without relying on color alone. Respect reduced-motion
preferences for camera movement, pulses, and event animation. Keep the SVG director map available
as a textual and low-GPU alternative to the 3D stage.
