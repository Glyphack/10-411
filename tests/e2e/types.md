# Infer Types

## Int

```uir
# type(%1): `i32, (), [2, 2]`
%1 = add 1 1

# error: "Types i32, (), [1, 1] and bool, (), [1, 1] are not compatible"
%2 = add 1 true

# type(%3): `i32, (3,), [2, 5]`
%3 = [2 5 3]
```
