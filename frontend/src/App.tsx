import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { api, hasToken, setToken } from "./api/client";
import type { Config, Me } from "./api/types";
import { Action, Problem } from "./components/ui";
import { Admin } from "./pages/Admin";
import { AdminOrderPage } from "./pages/AdminOrder";
import { OrderPage, Orders } from "./pages/Orders";
import { Shop } from "./pages/Shop";

const PEOPLE = [
  ["asha", "Asha, buyer"],
  ["meera", "Meera, buyer"],
  ["ravi", "Ravi, shop admin"],
];

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("GET", "/me"),
    enabled: hasToken(),
  });
}

function SignIn() {
  const client = useQueryClient();
  const config = useQuery({
    queryKey: ["config"],
    queryFn: () => api<Config>("GET", "/config"),
  });
  if (config.data?.auth_mode === "authkit")
    return <p>Sign in with your account to order. This shop uses the separate auth system.</p>;
  const enter = async (user: string) => {
    const { access_token } = await api<{ access_token: string }>("POST", "/demo-login", { user });
    setToken(access_token);
    // Also redraws the page: until now this query was switched off.
    client.setQueryData(["me"], await api<Me>("GET", "/me"));
  };
  return (
    <section className="signin">
      <h1>Who is shopping?</h1>
      <p>This is a demo, so there is no password.</p>
      {PEOPLE.map(([user, label]) => (
        <Action key={user} onClick={() => enter(user)}>
          {label}
        </Action>
      ))}
    </section>
  );
}

export function App() {
  const me = useMe();
  const client = useQueryClient();
  const navigate = useNavigate();
  const signOut = () => {
    setToken(null);
    client.clear();
    navigate("/");
  };
  const known = me.data;
  return (
    <>
      <header className="top">
        <Link to="/" className="brand">
          Chai & Co
        </Link>
        {known && (
          <>
            <nav aria-label="Main">
              <NavLink to="/" end>
                Shop
              </NavLink>
              <NavLink to="/orders">Your orders</NavLink>
              {known.is_admin && <NavLink to="/admin">Admin</NavLink>}
            </nav>
            <button type="button" className="plain" onClick={signOut}>
              Sign out {known.name.split(" ")[0]}
            </button>
          </>
        )}
      </header>
      <main>
        {me.error && <Problem error={me.error} />}
        {!known && !me.isFetching && <SignIn />}
        {known && (
          <Routes>
            <Route path="/" element={<Shop />} />
            <Route path="/orders" element={<Orders />} />
            <Route path="/orders/:id" element={<OrderPage />} />
            {known.is_admin && (
              <>
                <Route path="/admin" element={<Admin />} />
                <Route path="/admin/orders/:id" element={<AdminOrderPage />} />
              </>
            )}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        )}
      </main>
    </>
  );
}
