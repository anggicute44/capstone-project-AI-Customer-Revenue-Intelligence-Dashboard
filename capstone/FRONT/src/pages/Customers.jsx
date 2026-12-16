import Customer360Directory from "./Customer360Directory";

export default function Customers({
  language = "English",
  role = "Marketing",
  isDemo = false,
  initialGoldenCustomerId = null,
  onInitialCustomerClose,
}) {
  return (
    <Customer360Directory
      language={language}
      role={role}
      isDemo={isDemo}
      initialGoldenCustomerId={initialGoldenCustomerId}
      onInitialCustomerClose={onInitialCustomerClose}
    />
  );
}
