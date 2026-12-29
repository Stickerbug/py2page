type Item = { price: number; count?: number };

function subtotal(item: Item): number {
  return item.price * (item.count ?? 1);
}

const basket = { price: 12, count: 3 };
console.log(subtotal(basket));
