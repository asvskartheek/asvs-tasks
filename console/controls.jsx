// Adapted from shadcn/ui new-york-v4 Toggle Group. See LICENSE-shadcn.md.
import React from "react"
import * as Primitive from "@radix-ui/react-toggle-group"
const Context = React.createContext({})
export function ToggleGroup({
  variant = "outline",
  size = "sm",
  children,
  ...props
}) {
  return (
    <Primitive.Root
      data-slot="toggle-group"
      data-variant={variant}
      data-size={size}
      {...props}
    >
      <Context.Provider value={{ variant, size }}>{children}</Context.Provider>
    </Primitive.Root>
  )
}
export function ToggleGroupItem({ children, ...props }) {
  const { variant, size } = React.useContext(Context)
  return (
    <Primitive.Item
      data-slot="toggle-group-item"
      data-variant={variant}
      data-size={size}
      {...props}
    >
      {children}
    </Primitive.Item>
  )
}
