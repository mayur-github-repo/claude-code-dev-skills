# Weak tests vs strong tests

## Java (JUnit 5, Mockito, AssertJ)

Code under test:

```java
public class DiscountService {
    private final CustomerRepository customers;

    public DiscountService(CustomerRepository customers) {
        this.customers = customers;
    }

    public BigDecimal discountFor(long customerId, BigDecimal orderTotal) {
        Customer c = customers.findById(customerId)
                .orElseThrow(() -> new CustomerNotFoundException(customerId));
        if (orderTotal.compareTo(BigDecimal.valueOf(100)) < 0) {
            return BigDecimal.ZERO;
        }
        return c.isPremium()
                ? orderTotal.multiply(new BigDecimal("0.10"))
                : orderTotal.multiply(new BigDecimal("0.05"));
    }
}
```

Weak: it only proves the mock was called. It still passes if the discount rate or the threshold is
wrong.

```java
@Test
void discountFor_callsRepository() {
    when(customers.findById(1L)).thenReturn(Optional.of(new Customer(1L, true)));

    service.discountFor(1L, BigDecimal.TEN);

    verify(customers).findById(1L);
}
```

Strong: each test names a rule and checks the number it produces, including the boundary.

```java
@ExtendWith(MockitoExtension.class)
class DiscountServiceTest {

    @Mock CustomerRepository customers;
    @InjectMocks DiscountService service;

    @ParameterizedTest
    @CsvSource({
        "true,  100.00, 10.0000",
        "false, 100.00,  5.0000",
        "true,   99.99,  0"
    })
    void appliesRateByTierFromThreshold(boolean premium, BigDecimal total, BigDecimal expected) {
        when(customers.findById(7L)).thenReturn(Optional.of(new Customer(7L, premium)));

        BigDecimal discount = service.discountFor(7L, total);

        assertThat(discount).isEqualByComparingTo(expected);
    }

    @Test
    void throwsWhenCustomerIsMissing() {
        when(customers.findById(7L)).thenReturn(Optional.empty());

        assertThatThrownBy(() -> service.discountFor(7L, BigDecimal.valueOf(500)))
                .isInstanceOf(CustomerNotFoundException.class);
    }
}
```

Both sides of the threshold are there on purpose. The `100.00` rows fail if `< 0` becomes `<= 0`,
and the `99.99` row fails if the threshold check is removed or the limit moves down.

## TypeScript (Vitest; Jest is the same with `jest.fn()`)

Code under test:

```ts
export async function fetchActiveUsers(api: { get(path: string): Promise<User[]> }): Promise<string[]> {
  const users = await api.get('/users');
  return users.filter((u) => u.active).map((u) => u.email.toLowerCase());
}
```

Weak: the stub returns an empty list, so filtering and mapping are never exercised.

```ts
it('calls the API', async () => {
  const api = { get: vi.fn().mockResolvedValue([]) };
  await fetchActiveUsers(api);
  expect(api.get).toHaveBeenCalled();
});
```

Strong: real input that exercises the filter and the mapping, plus the error path.

```ts
describe('fetchActiveUsers', () => {
  it('returns lower-cased emails of active users only', async () => {
    const api = {
      get: vi.fn().mockResolvedValue([
        { email: 'A@Example.com', active: true },
        { email: 'b@example.com', active: false },
      ]),
    };

    const result = await fetchActiveUsers(api);

    expect(result).toEqual(['a@example.com']);
    expect(api.get).toHaveBeenCalledWith('/users');
  });

  it('propagates API errors', async () => {
    const api = { get: vi.fn().mockRejectedValue(new Error('503')) };

    await expect(fetchActiveUsers(api)).rejects.toThrow('503');
  });
});
```
