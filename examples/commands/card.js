export function total(items, tax = 0) {
  const subtotal = items.reduce((sum, item) => sum + item.price * item.count, 0)
  return Math.round(subtotal * (1 + tax) * 100) / 100
}
