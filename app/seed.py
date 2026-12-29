"""Seed an empty development database in one atomic transaction."""

import asyncio

from .auth import hasher
from .config import cfg
from .core import DB, engine, invalidate


async def seed():
    if cfg.mode == "production" or len(cfg.demo_password) < 10:
        raise RuntimeError("Development setup required")
    async with engine.begin() as conn:
        db = DB(conn)
        await db.run("select pg_advisory_xact_lock(29104)")
        if await db.one("select id from users where email='admin@example.com'"):
            return
        if await db.one("select id from users limit 1") or await db.one(
            "select id from products limit 1"
        ):
            raise RuntimeError("Use a fresh demo database")
        await db.run(
            """insert into users(email,name,password,role,verified)
        select (case when n=104 then 'admin' when n>100 then 'staff'||(n-100) else 'buyer'||n end)||'@example.com',
        (array['Asha','Meera','Raj','Kabir','Dev','Arya','Neha','Yash'])[1+n%8]||' Patel '||n,:pw,
        case when n=104 then 'admin' when n>100 then 'staff' else 'customer' end,true from generate_series(1,104)n""",
            pw=hasher.hash(cfg.demo_password),
        )
        await db.run("""insert into addresses(uid,line,city,state,pin,phone,shipping,billing)
        select id,'Flat '||id||', Sample Heights','Ahmedabad','Gujarat','380015','9000000000',true,true from users""")
        await db.run(
            """insert into categories(name) select unnest(array['Electronics','Smartphones','Laptops','Fashion','Books','Home appliances','Furniture','Sports','Accessories','Personal care'])"""
        )
        await db.run(
            "insert into brands(name) select unnest(array['Arvo','Nyra','Bela','Orbit','Sona','Cove','Halo','Dune','Vela','Ojas','Aster','Sage','Prism','Peak','Niva','Loop','Taal','Luma','Dusk','Aira'])"
        )
        await db.run("""insert into products(name,slug,description,category,brand,featured)
        select b.name||' '||item||' '||(20+b.id), 'shop-'||c.id||'-'||b.id, 'The '||b.name||' collection · '||c.name||'. Designed for everyday use. Synthetic demo product.',c.id,b.id,b.id%4=0
        from categories c cross join brands b cross join lateral (select (array['Headphones','Smartphone','Laptop','Jacket','Python Handbook','Mixer','Desk','Racket','Daypack','Trimmer'])[c.id] item) t order by b.id,c.id""")
        await db.run("""insert into variants(product,sku,attributes,price,original,stock)
        select p.id,'IN-'||p.id||'-'||x,jsonb_build_object('finish',case when x=1 then 'Graphite' else 'Pearl' end),cost,cost+20000,50 from products p cross join generate_series(1,2)x
        cross join lateral (select ((array[1599,17999,42999,1399,399,2799,7199,899,999,1299])[category]+brand*50+x*100)*100 cost)t order by p.id,x""")
        await db.run("insert into prices(variant,price) select id,price from variants")
        await db.run(
            "insert into movements(variant,delta,held,reason) select id,stock,0,'Initial stock' from variants"
        )
        await db.run("""insert into coupons(code,kind,amount,minimum,cap,expires,quota,per_user)
        select 'SAVE'||n,'percent',n,0,500000,now()+interval '1 year',1000,10 from generate_series(1,10)n""")
        await db.run("""insert into orders(uid,request_key,fingerprint,address,method,subtotal,discount,tax,shipping,total,status,created,expires,delivered)
        select a.uid,'seed-'||n,'seed',to_jsonb(a),'standard',v.price,0,v.price/20,0,v.price+v.price/20,s,t,t+interval '15 minutes',case when s='DELIVERED' then t+interval '2 days' end
        from generate_series(1,500)n join addresses a on a.uid=1+(n-1)%100 join variants v on v.id=1+(n-1)%400
        cross join lateral (select now()-((n%180)+3)*interval '1 day' t,case when n<=400 then 'DELIVERED' when n<=450 then 'SHIPPED' else 'CANCELLED' end s) z order by n""")
        await db.run(
            """insert into order_items select o.id,v.id,v.product,p.category,v.sku,p.name,v.price,1 from orders o join variants v on v.id=1+(o.id-1)%400 join products p on p.id=v.product"""
        )
        await db.run("""insert into payments(order_id,provider,reference,transaction_id,status,amount)
        select id,'mock','seed_'||id,case when id<=450 then 'seed_'||id end,case when id<=450 then 'CAPTURED' else 'FAILED' end,total from orders""")
        await db.run(
            "insert into shipments select id,'DEMO-'||id,created::date+3,status from orders where id<=450"
        )
        await db.run(
            """insert into timeline(order_id,status,created) select id,s,created+(n-1)*interval '12 hours' from orders cross join lateral unnest(case when id<=400 then array['PENDING_PAYMENT','CONFIRMED','PROCESSING','SHIPPED','DELIVERED'] when id<=450 then array['PENDING_PAYMENT','CONFIRMED','PROCESSING','SHIPPED'] else array['PENDING_PAYMENT','CANCELLED'] end) with ordinality a(s,n) order by id,n"""
        )
        await db.run(
            """insert into movements(variant,order_id,delta,held,reason,created) select variant,id,-1,0,'Sale',created from orders join order_items on id=order_id where id<=450"""
        )
        await db.run(
            "update variants set stock=stock-t.n from (select variant,count(*) n from order_items where order_id<=450 group by variant)t where id=t.variant"
        )
        await db.run(
            "insert into reviews(product,uid,rating,body,verified) select product,uid,3+id%3,'Useful and easy to use. Arrived on time.',true from orders join order_items on id=order_id where id<=300"
        )
        await db.run(
            "insert into invoices select id,'ShopSphere historical demo SS-'||id||' total in paise '||total from orders where id<=450"
        )
    await invalidate()


if __name__ == "__main__":
    asyncio.run(seed())
