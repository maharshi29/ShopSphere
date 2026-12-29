CREATE TABLE users(
 id serial PRIMARY KEY, email text UNIQUE NOT NULL, name text NOT NULL, password text NOT NULL,
 role text NOT NULL DEFAULT 'customer' CHECK(role in ('customer','staff','admin')),
 verified boolean NOT NULL DEFAULT false, active boolean NOT NULL DEFAULT true,
 photo text, preferences jsonb NOT NULL DEFAULT '{}', created timestamptz DEFAULT now());
CREATE TABLE sessions(
 id serial PRIMARY KEY, uid int NOT NULL REFERENCES users, digest text UNIQUE NOT NULL,
 created timestamptz DEFAULT now(), expires timestamptz NOT NULL, revoked boolean DEFAULT false);
CREATE INDEX session_owner ON sessions(uid);
CREATE TABLE tokens(digest text PRIMARY KEY, uid int NOT NULL REFERENCES users, purpose text NOT NULL, expires timestamptz NOT NULL);
CREATE TABLE addresses(id serial PRIMARY KEY, uid int NOT NULL REFERENCES users, line text NOT NULL, city text NOT NULL, state text NOT NULL, pin text NOT NULL, phone text NOT NULL, shipping boolean, billing boolean);
CREATE UNIQUE INDEX default_shipping ON addresses(uid) WHERE shipping;
CREATE UNIQUE INDEX default_billing ON addresses(uid) WHERE billing;
CREATE TABLE categories(id serial PRIMARY KEY, name text NOT NULL UNIQUE, parent int REFERENCES categories);
CREATE TABLE brands(id serial PRIMARY KEY, name text NOT NULL UNIQUE);
CREATE TABLE products(id serial PRIMARY KEY, name text NOT NULL, slug text NOT NULL UNIQUE,
 description text NOT NULL, category int NOT NULL REFERENCES categories, brand int NOT NULL REFERENCES brands,
 featured boolean DEFAULT false, archived boolean DEFAULT false, created timestamptz DEFAULT now(), updated timestamptz DEFAULT now(),
 search tsvector GENERATED ALWAYS AS (to_tsvector('english',name || ' ' || description)) STORED);
CREATE INDEX product_search ON products USING gin(search);
CREATE INDEX catalogue ON products(category,brand) WHERE NOT archived;
CREATE TABLE images(id serial PRIMARY KEY, product int NOT NULL REFERENCES products, path text NOT NULL);
CREATE TABLE variants(id serial PRIMARY KEY, product int NOT NULL REFERENCES products, sku text UNIQUE NOT NULL, attributes jsonb DEFAULT '{}',
 price bigint NOT NULL CHECK(price>0), original bigint NOT NULL CHECK(original>=price),
 stock int NOT NULL DEFAULT 0 CHECK(stock>=0), reserved int NOT NULL DEFAULT 0 CHECK(reserved between 0 and stock));
CREATE INDEX product_prices ON variants(product,price);
CREATE TABLE prices(id serial PRIMARY KEY, variant int NOT NULL REFERENCES variants, price bigint NOT NULL, created timestamptz DEFAULT now());
CREATE TABLE coupons(code text PRIMARY KEY, kind text NOT NULL CHECK(kind in ('percent','fixed')), amount bigint NOT NULL CHECK(amount>0 AND (kind='fixed' OR amount<=100)), minimum bigint NOT NULL, cap bigint NOT NULL, expires timestamptz NOT NULL, quota int NOT NULL, per_user int NOT NULL, product int REFERENCES products, category int REFERENCES categories, first_only boolean DEFAULT false, active boolean DEFAULT true);
CREATE TABLE carts(id serial PRIMARY KEY, uid int UNIQUE REFERENCES users, guest text UNIQUE, coupon text REFERENCES coupons, CHECK((uid IS NULL)<>(guest IS NULL)));
CREATE TABLE cart_items(cart int REFERENCES carts ON DELETE CASCADE,variant int REFERENCES variants, qty int NOT NULL CHECK(qty between 1 and 99), PRIMARY KEY(cart,variant));
CREATE TABLE wishlist(uid int REFERENCES users, variant int REFERENCES variants, PRIMARY KEY(uid,variant));
CREATE TABLE orders(id serial PRIMARY KEY, uid int NOT NULL REFERENCES users, request_key text NOT NULL, fingerprint text NOT NULL, address jsonb NOT NULL, method text NOT NULL, subtotal bigint NOT NULL, discount bigint NOT NULL, tax bigint NOT NULL, shipping bigint NOT NULL, total bigint NOT NULL CHECK(total>=0 AND total=subtotal-discount+tax+shipping), status text NOT NULL, created timestamptz DEFAULT now(), expires timestamptz NOT NULL, delivered timestamptz, UNIQUE(uid,request_key));
CREATE INDEX pending ON orders(expires) WHERE status='PENDING_PAYMENT';
CREATE INDEX history ON orders(uid,id DESC);
CREATE TABLE order_items(order_id int REFERENCES orders,variant int REFERENCES variants, product int NOT NULL REFERENCES products, category int NOT NULL REFERENCES categories, sku text NOT NULL,name text NOT NULL,price bigint NOT NULL,qty int NOT NULL CHECK(qty>0), PRIMARY KEY(order_id,variant));
CREATE TABLE movements(id serial PRIMARY KEY,variant int NOT NULL REFERENCES variants,order_id int REFERENCES orders,delta int NOT NULL,held int NOT NULL,reason text NOT NULL,created timestamptz DEFAULT now());
CREATE INDEX ledger ON movements(variant,id);
CREATE TABLE redemptions(order_id int PRIMARY KEY REFERENCES orders,code text NOT NULL REFERENCES coupons,uid int NOT NULL REFERENCES users, released boolean DEFAULT false);
CREATE INDEX usage_limit ON redemptions(code,uid) WHERE NOT released;
CREATE TABLE timeline(id serial PRIMARY KEY,order_id int NOT NULL REFERENCES orders,status text NOT NULL,created timestamptz DEFAULT now());
CREATE INDEX tracking ON timeline(order_id,id);
CREATE TABLE payments(order_id int PRIMARY KEY REFERENCES orders, provider text NOT NULL, reference text UNIQUE, transaction_id text UNIQUE, status text NOT NULL, amount bigint NOT NULL, refunded bigint NOT NULL DEFAULT 0 CHECK(refunded between 0 and amount));
CREATE TABLE payment_events(event text PRIMARY KEY,order_id int NOT NULL REFERENCES payments, outcome text NOT NULL, created timestamptz DEFAULT now());
CREATE TABLE refunds(id serial PRIMARY KEY,order_id int NOT NULL REFERENCES payments,request_key text NOT NULL,amount bigint NOT NULL CHECK(amount>0),status text NOT NULL,created timestamptz DEFAULT now(),UNIQUE(order_id,request_key));
CREATE TABLE shipments(order_id int PRIMARY KEY REFERENCES orders,tracking text UNIQUE NOT NULL,eta date NOT NULL,status text NOT NULL);
CREATE TABLE returns(order_id int PRIMARY KEY REFERENCES orders,reason text NOT NULL,status text NOT NULL,created timestamptz DEFAULT now());
CREATE TABLE return_items(order_id int REFERENCES returns,variant int REFERENCES variants,qty int NOT NULL CHECK(qty>0),PRIMARY KEY(order_id,variant),FOREIGN KEY(order_id,variant) REFERENCES order_items);
CREATE TABLE reviews(id serial PRIMARY KEY, product int NOT NULL REFERENCES products, uid int NOT NULL REFERENCES users,rating int CHECK(rating between 1 and 5) NOT NULL,body text NOT NULL,verified boolean NOT NULL,visible boolean DEFAULT true, UNIQUE(product,uid));
CREATE TABLE outbox(id serial PRIMARY KEY,uid int NOT NULL REFERENCES users,subject text NOT NULL,payload text NOT NULL,attempts int DEFAULT 0, due timestamptz DEFAULT now(),sent timestamptz,created timestamptz DEFAULT now());
CREATE INDEX dispatch ON outbox(due) WHERE sent IS NULL;
CREATE TABLE audit(id serial PRIMARY KEY,uid int REFERENCES users,action text NOT NULL,created timestamptz DEFAULT now());
CREATE TABLE invoices(order_id int PRIMARY KEY REFERENCES orders,body text NOT NULL);
