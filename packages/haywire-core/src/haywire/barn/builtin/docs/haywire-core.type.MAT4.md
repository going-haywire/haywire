# Matrix 4x4

4x4 matrix: a 3D transform, a view or a projection

A 4x4 matrix of floats, starting as the identity.

Rows come first: `m[row][col]`, as in numpy and OpenCV, so `np.array(m)` gives the
matrix. Data from OpenGL lists columns first and needs transposing.

## Reference

- Key: `haywire-core:type:MAT4` · kind: type · class: `MAT4`
- wire_type: `haywire-core:wire:DataWire`
- default: `{'value': [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]}`
- widget_key: `haywire-core:widget:MatrixWidget`
- color: `#757575`
