const $ = (id) => document.getElementById(id),
  view = $("view"),
  links = $("links");
let me = null,
  access = "",
  guest = sessionStorage.guest || "",
  page = 1,
  filters = "",
  timer,
  checkoutKey = "",
  shipping = "standard";
const esc = (x) =>
  String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const money = (x) =>
  Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(
    x / 100,
  );
const btn = (title, go, primary = false) =>
  '<button type="button" class="' +
  (primary ? "primary" : "") +
  '" data-go="' +
  esc(go) +
  '">' +
  esc(title) +
  "</button>";
const field = (name, label, type = "text", value = "") =>
  "<label>" +
  label +
  '<input required name="' +
  name +
  '" type="' +
  type +
  '" value="' +
  esc(value) +
  '"></label>';
const form = (id, body, title) =>
  '<form data-form="' +
  id +
  '">' +
  body +
  '<button class="primary">' +
  title +
  "</button></form>";
const card = (body) => "<article>" + body + "</article>";
const row = (l, r) => '<div class="row">' + l + "<div>" + r + "</div></div>";
const badge = (x) => '<span class="badge">' + esc(x) + "</span>";
const list = (items, render) =>
  items.map(render).join("") || card("Nothing here yet.");
const show = (title, html) => {
  view.innerHTML = "<h2>" + esc(title) + "</h2>" + html;
  window.scrollTo(0, 0);
};
function notice(msg) {
  clearTimeout(timer);
  $("notice").textContent = msg;
  $("notice").hidden = false;
  timer = setTimeout(() => ($("notice").hidden = true), 3800);
}
async function api(path, method = "GET", body, key) {
  let headers = {};
  if (access) headers.Authorization = "Bearer " + access;
  if (guest) headers["X-Guest"] = guest;
  if (key) headers["Idempotency-Key"] = key;
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  let r = await fetch("/api/v1/" + path, { headers, method, body });
  if (r.ok && path.endsWith("/invoice")) return r.blob();
  let data = await r.json();
  if (!r.ok) {
    if (r.status === 401 && access) {
      access = "";
      me = null;
      nav();
      login();
    }
    throw Error(data.error?.message || "Request failed");
  }
  return data;
}
const post = (p, b) => api(p, "POST", b),
  del = (p) => api(p, "DELETE");
function nav() {
  links.innerHTML =
    btn("Shop", "store") +
    btn("Wishlist", "wish") +
    btn("Bag", "bag") +
    (me
      ? btn("Orders", "orders") +
        btn(me.name.split(" ")[0], "profile") +
        (me.role !== "customer" ? btn("Manage", "admin", true) : "") +
        btn("Log out", "out")
      : btn("Sign in", "login", true));
}
async function ensureCart() {
  if (!me && !guest) {
    guest = (await post("cart/guest")).guest;
    sessionStorage.guest = guest;
  }
}
function login() {
  show(
    "",
    '<section class="narrow">' +
      card(
        "<h2>Welcome back</h2>" +
          form(
            "login",
            field("email", "Email", "email") +
              field("password", "Password", "password"),
            "Sign in",
          ) +
          btn("Create an account", "register") +
          btn("Verify email", "verify") +
          btn("Forgot password", "forgot") +
          btn("Reset with code", "reset"),
      ) +
      "</section>",
  );
}
const shapes = [
  '<path d="M46 89V67a44 44 0 0 1 88 0v22" fill="none" stroke-width="10"/><rect x="36" y="64" width="28" height="51" rx="12"/><rect x="116" y="64" width="28" height="51" rx="12"/>',
  '<rect x="58" y="9" width="64" height="122" rx="12"/><rect x="63" y="15" width="54" height="110" rx="9" fill="url(#g)"/><path d="M81 20h18" stroke-width="5"/>',
  '<rect x="26" y="24" width="128" height="84" rx="7"/><rect x="32" y="30" width="116" height="72" fill="url(#g)"/><path d="M26 108h128l18 8q-1 5-10 5H18q-9 0-10-5Z" fill="#829093"/>',
  '<path d="M66 15l24 13 24-13 32 18 19 73-21 6-18-52 2 65H52l2-65-18 52-21-6 19-73Z"/><path d="M90 28v97M60 90l17-9m43 9-17-9" stroke="white"/>',
  '<rect x="45" y="17" width="90" height="112" rx="4" fill="white"/><rect x="45" y="10" width="90" height="112" rx="4"/><path d="M60 10v112m9-90h54M69 42h38" stroke="white"/><circle cx="98" cy="83" r="18" fill="url(#g)"/>',
  '<path d="M57 14h66l-9 70H66Z" fill="url(#g)"/><path d="M64 84h52l9 39H55Z"/><circle cx="90" cy="104" r="7" fill="white"/><path d="M53 13h74" stroke-width="7"/>',
  '<path d="M28 62h124v12H28Zm8 12h8v50h-8Zm100 0h8v50h-8Z"/><rect x="30" y="75" width="45" height="22" fill="url(#g)"/>',
  '<g transform="rotate(32 90 70)"><ellipse cx="90" cy="46" rx="32" ry="40" fill="url(#g)" stroke-width="6"/><path d="M90 86v50" stroke-width="10"/></g>',
  '<rect x="74" y="10" width="32" height="20" rx="10" fill="none" stroke-width="5"/><rect x="47" y="20" width="86" height="108" rx="25"/><rect x="57" y="72" width="66" height="45" rx="12" fill="url(#g)"/>',
  '<rect x="70" y="20" width="40" height="105" rx="17"/><path d="M64 12h52v20H64Z" fill="url(#g)"/><circle cx="90" cy="65" r="6" fill="white"/>',
];
function art(p) {
  return (
    '<button class="art tone-' +
    (p.id % 4) +
    '" aria-label="View ' +
    esc(p.name) +
    '" data-go="product:' +
    p.id +
    '">' +
    (p.image
      ? '<img alt="" src="' + esc(p.image) + '">'
      : '<svg viewBox="0 0 180 145" fill="#253e40" stroke="#253e40" stroke-width="2"><defs><linearGradient id="g"><stop stop-color="#99cbb4"/><stop offset="1" stop-color="#396563"/></linearGradient></defs><ellipse cx="90" cy="133" rx="63" ry="5" opacity=".12"/>' +
        shapes[(p.category - 1) % 10] +
        "</svg>") +
    "</button>"
  );
}
async function store() {
  let params = new URLSearchParams(filters),
    [data, cats] = await Promise.all([
      api("products?" + filters + "&page=" + page),
      api("categories"),
    ]);
  view.innerHTML =
    '<section class="hero"><small>SHOPSPHERE &nbsp; / &nbsp; COLLECTION 01</small><h1>Everyday essentials.</h1><p>Explore technology, home, books and more.</p></section>' +
    form(
      "search",
      '<input type="search" aria-label="Search" placeholder="Search the collection…" name="q" value="' +
        esc(params.get("q")) +
        '"><select aria-label="Category" name="category"><option value="">All categories</option>' +
        cats
          .map(
            (c) =>
              '<option value="' +
              c.id +
              '" ' +
              (params.get("category") == c.id ? "selected" : "") +
              ">" +
              esc(c.name) +
              "</option>",
          )
          .join("") +
        '</select><input type="number" min="1" name="maximum" aria-label="Maximum rupees" placeholder="Max ₹" value="' +
        (Number(params.get("maximum")) / 100 || "") +
        '"><select aria-label="Sort" name="sort">' +
        ["new", "price", "high", "rating"]
          .map(
            (s, i) =>
              '<option value="' +
              s +
              '" ' +
              (params.get("sort") === s ? "selected" : "") +
              ">" +
              ["Newest", "Price ↑", "Price ↓", "Rating"][i] +
              "</option>",
          )
          .join("") +
        "</select>",
      "Search",
    ) +
    row("<h2>Explore products</h2>", badge(data.meta.total + " results")) +
    '<section class="grid">' +
    list(
      data.items,
      (p) =>
        '<div class="card">' +
        art(p) +
        row(
          "<h3>" + esc(p.name) + "</h3>",
          badge(+p.rating ? "★ " + p.rating : "New"),
        ) +
        row(
          "<strong>" + money(p.price) + "</strong>",
          btn("View →", "product:" + p.id),
        ) +
        "</div>",
    ) +
    "</section>" +
    row(
      page > 1 ? btn("Previous", "prev") : "",
      page * 12 < data.meta.total ? btn("Next", "next") : "",
    );
}
async function product(id) {
  const p = await api("products/" + id),
    r = await api("products/" + id + "/reviews");
  show(
    p.name,
    '<section class="grid">' +
      card(art(p) + esc(p.description)) +
      card(
        list(p.variants, (v) =>
          row(
            "<p>" +
              esc(Object.values(v.attributes).join(" ")) +
              " · " +
              money(v.price) +
              "<br><small>" +
              v.available +
              " available · " +
              esc(v.sku) +
              "</small></p>",
            btn("Save", "save:" + v.id) +
              (v.available ? btn("Add to bag", "add:" + v.id, true) : ""),
          ),
        ),
      ) +
      "</section><h3>Reviews</h3>" +
      (me
        ? form(
            "review:" + id,
            field("rating", "Stars (1–5)", "number", 5) +
              field("body", "Review"),
            "Save review",
          )
        : "") +
      list(r.items, (i) =>
        card(
          badge("★ " + i.rating) +
            " " +
            esc(i.body) +
            (i.verified ? " · Verified purchase" : ""),
        ),
      ) +
      "<h3>Related</h3>" +
      p.related.map((x) => btn(x.name, "product:" + x.id)).join(""),
  );
}
const addressForm = () =>
  form(
    "address",
    ["line", "city", "state", "pin", "phone"].map((k) => field(k, k)).join(""),
    "Save address",
  );
async function bag() {
  await ensureCart();
  const b = await api("cart?method=" + shipping),
    addresses = me ? await api("addresses") : [];
  if (b.pending_order)
    return show(
      "Reserved bag",
      card(
        "Order SS-" +
          b.pending_order +
          " · " +
          money(b.total) +
          "<p>Complete payment or cancel to edit your bag.</p>" +
          btn("Resume order", "order:" + b.pending_order, true),
      ),
    );
  show(
    "Shopping bag",
    list(b.items, (i) =>
      card(
        row(
          "<b>" + esc(i.name) + "</b> · " + money(i.price * i.qty),
          btn("−", "qty:" + i.variant + ":" + (i.qty - 1)) +
            " " +
            i.qty +
            " " +
            btn("+", "qty:" + i.variant + ":" + (i.qty + 1)) +
            btn("Remove", "remove:" + i.variant),
        ),
      ),
    ) +
      (b.items.length
        ? card(
            ["subtotal", "discount", "tax", "shipping", "total"]
              .map((k) => row(k, money(b[k])))
              .join("") +
              (me
                ? (b.coupon
                    ? btn("Remove " + b.coupon, "uncoupon")
                    : form("coupon", field("code", "Coupon code"), "Apply")) +
                  btn("Standard", "standard", shipping === "standard") +
                  btn("Express", "express", shipping === "express") +
                  (addresses.length
                    ? form(
                        "checkout",
                        '<label>Deliver to<select name="address">' +
                          addresses
                            .map(
                              (a) =>
                                '<option value="' +
                                a.id +
                                '">' +
                                esc(a.line + ", " + a.city) +
                                "</option>",
                            )
                            .join("") +
                          "</select></label>",
                        "Reserve & checkout",
                      )
                    : addressForm())
                : btn("Sign in to checkout", "login", true)),
          )
        : ""),
  );
}
async function order(id) {
  const o = await api("orders/" + id),
    staff = me.role !== "customer",
    next = {
      CONFIRMED: "PROCESSING",
      PROCESSING: "SHIPPED",
      SHIPPED: "DELIVERED",
    }[o.status],
    act = {
      REQUESTED: "APPROVED",
      APPROVED: "PICKED_UP",
      PICKED_UP: "RECEIVED",
    }[o.return.status];
  show(
    "Order SS-" + id,
    card(
      row(badge(o.status) + " " + badge(o.payment), money(o.total)) +
        o.items
          .map((i) =>
            row(
              esc(i.name) + " × " + i.qty,
              btn("View product", "product:" + i.product),
            ),
          )
          .join("") +
        "<p>" +
        esc(o.address.line + ", " + o.address.city) +
        "</p>" +
        o.timeline
          .map(
            (i) =>
              "<p>" +
              esc(new Date(i.created).toLocaleString()) +
              " · " +
              esc(i.status) +
              "</p>",
          )
          .join("") +
        (o.shipment.tracking
          ? "Tracking " +
            esc(o.shipment.tracking) +
            " · Estimated " +
            esc(o.shipment.eta)
          : "") +
        "<p>Refunded " +
        money(o.refunded) +
        "</p>" +
        badge(o.return.status || "No return"),
    ) +
      (o.status === "PENDING_PAYMENT" &&
      o.uid === me.id &&
      o.provider === "mock"
        ? btn("Simulate payment", "pay:" + id, true) +
          btn("Simulate failure", "fail:" + id)
        : "") +
      (["PENDING_PAYMENT", "CONFIRMED", "PROCESSING"].includes(o.status)
        ? btn("Cancel order", "cancel:" + id)
        : "") +
      (o.transaction_id && o.timeline.some((t) => t.status === "CONFIRMED")
        ? btn("Invoice ↓", "invoice:" + id)
        : "") +
      (staff && next && (o.payment !== "REFUNDED" || next === "DELIVERED")
        ? btn("Mark " + next, "advance:" + id + ":" + next, true)
        : "") +
      (staff && act
        ? btn("Return → " + act, "receive:" + id + ":" + act, true) +
          (act === "APPROVED"
            ? btn("Reject", "receive:" + id + ":REJECTED")
            : "")
        : "") +
      (o.uid === me.id &&
      ["CANCELLED", "EXPIRED", "DELIVERED", "RETURNED"].includes(o.status)
        ? btn("Buy again", "reorder:" + id)
        : "") +
      (o.status === "DELIVERED" && !o.return.status
        ? form(
            "return:" + id,
            field("reason", "Why are you returning this order?"),
            "Request full return",
          )
        : ""),
  );
}
async function admin() {
  let html =
    btn("Manage orders", "manage") + btn("Products & inventory", "inventory");
  if (me.role === "admin") {
    const d = await api("admin/analytics");
    html +=
      btn("Customers", "customers") +
      btn("Coupons", "coupons") +
      '<section class="grid">' +
      ["customers", "orders", "net", "refunds"]
        .map((k, i) =>
          card(k + "<h2>" + (i < 2 ? d[k] : money(d[k])) + "</h2>"),
        )
        .join("") +
      "</section><h3>Monthly net sales</h3>" +
      card(
        d.month
          .map((m) =>
            row(
              esc(m.period),
              '<meter class="sales" value="' +
                m.revenue +
                '" max="' +
                Math.max(1, ...d.month.map((x) => x.revenue)) +
                '"></meter> ' +
                money(m.revenue),
            ),
          )
          .join(""),
      ) +
      "<h3>Low stock</h3>" +
      list(d.low, (i) => card(esc(i.sku) + " · " + i.available));
  }
  show("Operations", html);
}
const pager = (action, offset, length, size) =>
  row(
    offset ? btn("Previous", action + ":" + (offset - size)) : "",
    length > size ? btn("Next", action + ":" + (offset + size)) : "",
  );
const orders = async (staff, offset) => {
  const path = staff ? "admin/orders" : "orders";
  const items = await api(path + "?offset=" + offset);
  const more =
    items.length === 50 &&
    (await api(path + "?offset=" + (offset + 50))).length;
  show(
    staff ? "Manage orders" : "My orders",
    list(items, (o) =>
      card(
        row(
          "SS-" + o.id + " · " + money(o.total) + " " + badge(o.status),
          btn("Track", "order:" + o.id),
        ),
      ),
    ) +
      pager(
        staff ? "manage" : "orders",
        offset,
        items.length + (more ? 1 : 0),
        50,
      ),
  );
};
async function go(action) {
  const [op, id, arg] = action.split(":");
  if (op === "theme") return document.body.classList.toggle("dark");
  if (op === "store") {
    filters = "";
    page = 1;
    return store();
  }
  if (op === "next" || op === "prev") {
    page += op === "next" ? 1 : -1;
    return store();
  }
  if (op === "product") return product(id);
  if (op === "bag") return bag();
  if (op === "login") return login();
  if (op === "forgot")
    return show(
      "Recover account",
      form("forgot", field("email", "Email", "email"), "Send reset code"),
    );
  if (op === "reset")
    return show(
      "Reset password",
      form(
        "reset",
        field("token", "Code from Mailpit") +
          field("password", "New password (10+ characters)", "password"),
        "Change password",
      ),
    );
  if (op === "register")
    return show(
      "Create account",
      form(
        "register",
        field("name", "Name") +
          field("email", "Email", "email") +
          field("password", "Password (10+ characters)", "password"),
        "Register",
      ),
    );
  if (op === "verify")
    return show(
      "Verify your email",
      card(
        "Copy the code from your local Mailpit inbox." +
          form("verify", field("token", "Verification code"), "Verify"),
      ),
    );
  if (op === "add") {
    await ensureCart();
    await post("cart/items", { variant: +id, qty: 1 });
    checkoutKey = "";
    return notice("Added to bag");
  }
  if (op === "remove" || op === "qty") {
    if (op === "remove" || +arg === 0) await del("cart/items/" + id);
    else await api("cart/items/" + id, "PATCH", { qty: +arg });
    checkoutKey = "";
    return bag();
  }
  if (!me) return login();
  if (op === "out") {
    await post("auth/logout");
    me = null;
    checkoutKey = "";
    access = "";
    nav();
    return go("store");
  }
  if (op === "profile")
    return show(
      me.name,
      card(
        esc(me.email) +
          " " +
          badge(me.role) +
          form(
            "profile",
            field("name", "Name", "text", me.name),
            "Update name",
          ),
      ) +
        "<h3>Delivery addresses</h3>" +
        list(await api("addresses"), (a) =>
          card(
            row(
              esc(a.line + " · " + a.city + " " + a.pin),
              btn("Delete", "delete:" + a.id),
            ),
          ),
        ) +
        addressForm(),
    );
  if (op === "delete" && confirm("Remove this address?")) {
    await del("addresses/" + id);
    return go("profile");
  }
  if (op === "save") {
    await api("wishlist/" + id, "PUT");
    return notice("Saved");
  }
  if (op === "wish")
    return show(
      "Wishlist",
      list(await api("wishlist"), (i) =>
        card(
          row(
            esc(i.name) + " · " + money(i.price),
            (i.available
              ? btn("Move to bag", "move:" + i.variant)
              : badge("Unavailable")) + btn("Remove", "unmark:" + i.variant),
          ),
        ),
      ),
    );
  if (op === "move" || op === "unmark") {
    if (op === "move") await post("wishlist/" + id + "/move");
    else await del("wishlist/" + id);
    return go("wish");
  }
  if (op === "standard" || op === "express") {
    shipping = op;
    checkoutKey = "";
    return bag();
  }
  if (op === "uncoupon") {
    await del("cart/coupon");
    checkoutKey = "";
    return bag();
  }
  if (op === "orders" || op === "manage")
    return orders(op === "manage", Number(id || 0));
  if (op === "order") return order(id);
  if (op === "reorder") {
    await post("orders/" + id + "/reorder");
    checkoutKey = "";
    return bag();
  }
  if (op === "invoice") {
    let a = document.createElement("a");
    a.href = URL.createObjectURL(await api("orders/" + id + "/invoice"));
    a.download = "SS-" + id + ".txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    return;
  }
  if (op === "admin") return admin();
  if (op === "inventory") {
    const offset = Number(id || 0);
    const products = await api("products?size=100&page=" + (offset / 100 + 1));
    const options = (items) =>
      items
        .map((i) => '<option value="' + i.id + '">' + esc(i.name) + "</option>")
        .join("");
    return show(
      "Products & inventory",
      card(
        form(
          "newproduct",
          field("name", "Name") +
            field("slug", "URL slug") +
            field("description", "Description") +
            '<label>Brand<select name="brand">' +
            options(await api("brands")) +
            '</select></label><label>Category<select name="category">' +
            options(await api("categories")) +
            "</select></label>",
          "Create product",
        ),
      ) +
        card(
          form(
            "variant",
            field("id", "Product ID", "number") +
              field("sku", "SKU") +
              field("price", "Price in paise", "number") +
              field("stock", "Stock", "number"),
            "Add variant",
          ),
        ) +
        card(
          form(
            "stock",
            field("id", "Variant ID", "number") +
              field("delta", "Adjustment", "number") +
              field("reason", "Reason"),
            "Adjust stock",
          ),
        ) +
        list(products.items, (p) =>
          card(
            "#" +
              p.id +
              " " +
              esc(p.name) +
              " · " +
              p.variants
                .map(
                  (v) => "Variant " + v.id + " (" + v.available + " available)",
                )
                .join(", "),
          ),
        ) +
        pager("inventory", offset, products.meta.total - offset, 100),
    );
  }
  if (op === "customers") {
    const offset = Number(id || 0);
    const users = await api("admin/users?offset=" + offset);
    const more =
      users.length === 100 &&
      (await api("admin/users?offset=" + (offset + 100))).length;
    return show(
      "Customers",
      list(users, (u) =>
        card(
          row(
            esc(u.name) + " " + badge(u.role),
            u.id === me.id
              ? ""
              : btn(
                  u.active ? "Deactivate" : "Activate",
                  "toggle:" + u.id + ":" + u.role + "," + !u.active,
                ),
          ),
        ),
      ) + pager("customers", offset, users.length + (more ? 1 : 0), 100),
    );
  }
  if (op === "toggle" && confirm("Change account status?")) {
    let [role, active] = arg.split(",");
    await api("admin/users/" + id, "PATCH", {
      role,
      active: active === "true",
    });
    return go("customers");
  }
  if (op === "coupons")
    return show(
      "Coupons",
      form(
        "couponNew",
        field("code", "Code") +
          field("amount", "Percent", "number") +
          field("expires", "Valid through (India)", "date"),
        "Create",
      ) +
        list(await api("admin/coupons"), (c) =>
          card(
            row(
              esc(c.code) + " · " + c.used + " uses",
              btn(
                c.active ? "Pause" : "Activate",
                "couponToggle:" + c.code + ":" + !c.active,
              ),
            ),
          ),
        ),
    );
  if (op === "couponToggle") {
    await api("admin/coupons/" + id + "?active=" + arg, "PATCH");
    return go("coupons");
  }
  if (
    ["pay", "fail", "advance", "receive", "cancel"].includes(op) &&
    confirm("Confirm this order update?")
  ) {
    const paths = {
      pay: "payments/" + id + "/simulate?outcome=CAPTURED",
      fail: "payments/" + id + "/simulate?outcome=FAILED",
      advance: "admin/orders/" + id + "/" + arg,
      receive: "admin/returns/" + id + "/" + arg,
      cancel: "orders/" + id + "/cancel",
    };
    await post(paths[op]);
    return order(id);
  }
}
async function submit(f) {
  const [op, id] = f.dataset.form.split(":"),
    x = Object.fromEntries(new FormData(f));
  if (op === "search") {
    page = 1;
    if (x.maximum) x.maximum *= 100;
    filters = new URLSearchParams(
      Object.entries(x).filter(([, v]) => v),
    ).toString();
    return store();
  }
  if (op === "login") {
    access = (await post("auth/login", x)).access_token;
    checkoutKey = "";
    guest = "";
    delete sessionStorage.guest;
    me = await api("users/me");
    nav();
    return me.role === "customer" ? store() : admin();
  }
  if (op === "forgot" || op === "reset") {
    await post("auth/" + op, x);
    if (op === "forgot") return go("reset");
    notice("Password updated");
    return login();
  }
  if (op === "register") {
    await post("auth/register", x);
    return go("verify");
  }
  if (op === "verify") {
    await post("auth/verify", x);
    notice("Verified");
    return login();
  }
  if (op === "address") {
    await post("addresses", x);
    return bag();
  }
  if (op === "profile") {
    await api("users/me", "PATCH", x);
    me = await api("users/me");
    nav();
    return go("profile");
  }
  if (op === "review") {
    await api("products/" + id + "/reviews", "PUT", x);
    return product(id);
  }
  if (op === "coupon") {
    await api("cart/coupon", "PUT", x);
    checkoutKey = "";
    return bag();
  }
  if (op === "checkout") {
    if (f.dataset.address !== x.address) {
      checkoutKey = "";
      f.dataset.address = x.address;
    }
    checkoutKey ||= crypto.randomUUID();
    let o = await api(
      "checkout",
      "POST",
      { address: +x.address, method: shipping },
      checkoutKey,
    );
    checkoutKey = "";
    return order(o.id);
  }
  if (op === "return") {
    await post("orders/" + id + "/return", x);
    return order(id);
  }
  if (op === "couponNew") {
    x.expires = new Date(x.expires + "T23:59:59.999+05:30").toISOString();
    await post("admin/coupons", { ...x, kind: "percent" });
    return go("coupons");
  }
  if (op === "newproduct") {
    const p = await post("admin/products", x);
    notice("Created product #" + p.id + " · add a variant");
    f.reset();
    document.querySelector("[data-form=variant] input").value = p.id;
    return;
  }
  const target = x.id;
  delete x.id;
  if (op === "variant")
    await post("admin/products/" + target + "/variants", {
      ...x,
      original: x.price,
    });
  if (op === "stock") await post("admin/inventory/" + target, x);
  return go("inventory");
}
async function run(fn) {
  if (document.body.classList.contains("busy")) return;
  document.body.classList.add("busy");
  try {
    await fn();
  } catch (e) {
    notice(e.message);
    if (e.message.includes("Coupon"))
      view.innerHTML = card(btn("Remove invalid coupon", "uncoupon"));
  } finally {
    document.body.classList.remove("busy");
  }
}
document.onclick = (e) => {
  let b = e.target.closest("[data-go]");
  if (b) run(() => go(b.dataset.go));
};
document.onsubmit = (e) => {
  e.preventDefault();
  run(() => submit(e.target));
};
nav();
run(store);
