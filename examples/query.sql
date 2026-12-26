select p.name, sum(i.quantity) as sold, sum(i.quantity * p.price) as total
from products p join order_items i on p.id = i.product_id
where p.category = 'Books' and p.price > 5
group by p.name order by total desc limit 10;
