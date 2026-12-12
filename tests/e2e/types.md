# Infer Types

## Int

```uir
%1 = add 1 1
# type(%1): `i32, (), [1, 1]`

# error: "Types i32, (), [1, 1] and bool, (), [0, 1] are not compatible"
%2 = add 1 true
```
