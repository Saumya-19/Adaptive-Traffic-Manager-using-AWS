const products = [
    {
        id: 1,
        name: "Classic Sneakers",
        category: "Fashion",
        price: 2499,
        rating: 4.9,
        image: "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=500"
    },
    {
        id: 2,
        name: "Premium Headphones",
        category: "Electronics",
        price: 3299,
        rating: 4.8,
        image: "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=500"
    },
    {
        id: 3,
        name: "Smart Watch",
        category: "Electronics",
        price: 2799,
        rating: 4.7,
        image: "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=500"
    },
    {
        id: 4,
        name: "Travel Backpack",
        category: "Fashion",
        price: 1899,
        rating: 4.8,
        image: "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?w=500"
    },
    {
        id: 5,
        name: "Coffee Maker",
        category: "Home",
        price: 1499,
        rating: 4.6,
        image: "https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?w=500"
    },
    {
        id: 6,
        name: "Modern Backpack",
        category: "Fashion",
        price: 2199,
        rating: 4.7,
        image: "https://images.unsplash.com/photo-1622560480654-d96214fdc887?w=500"
    },
    {
        id: 7,
        name: "Wireless Audio",
        category: "Electronics",
        price: 1999,
        rating: 4.8,
        image: "https://images.unsplash.com/photo-1484704849700-f032a568e944?w=500"
    },
    {
        id: 8,
        name: "Home Decor",
        category: "Home",
        price: 999,
        rating: 4.5,
        image: "https://images.unsplash.com/photo-1600210492486-724fe5c67fb0?w=500"
    }
];

let cart = [];
let wishlist = [];

// Display Products
function displayProducts(list = products) {
    const grid = document.getElementById("product-grid");

    grid.innerHTML = list.map(product => `
        <div class="product-card">

            <button class="wishlist ${wishlist.includes(product.id) ? 'liked' : ''}"
                onclick="toggleWishlist(${product.id})">
                ${wishlist.includes(product.id) ? '♥' : '♡'}
            </button>

            <img src="${product.image}" alt="${product.name}">

            <p class="category">${product.category}</p>

            <h3>${product.name}</h3>

            <div class="rating">
                ★★★★★ ${product.rating}
            </div>

            <div class="product-bottom">

                <span class="price">
                    ₹${product.price.toLocaleString("en-IN")}
                </span>

                <button class="add-btn"
                    onclick="addToCart(${product.id})">
                    +
                </button>

            </div>
        </div>
    `).join("");
}

// Filter Products
function filterProducts(category, button) {

    document.querySelectorAll(".filter").forEach(btn => {
        btn.classList.remove("active");
    });

    button.classList.add("active");

    if (category === "All") {
        displayProducts(products);
    } else {
        const filtered = products.filter(
            product => product.category === category
        );

        displayProducts(filtered);
    }
}

// Wishlist
function toggleWishlist(id) {

    if (wishlist.includes(id)) {
        wishlist = wishlist.filter(item => item !== id);
    } else {
        wishlist.push(id);
    }

    displayProducts(
        document.querySelector(".filter.active").textContent === "All"
            ? products
            : products.filter(p =>
                p.category === document.querySelector(".filter.active").textContent
            )
    );
}

// Add to Cart
function addToCart(id) {

    const existing = cart.find(item => item.id === id);

    if (existing) {
        existing.quantity++;
    } else {
        cart.push({
            id: id,
            quantity: 1
        });
    }

    updateCart();

    alert("Product added to cart!");
}

// Update Cart
function updateCart() {

    const cartItems = document.getElementById("cart-items");

    const count = cart.reduce(
        (total, item) => total + item.quantity, 0
    );

    document.getElementById("cart-count").textContent = count;

    if (cart.length === 0) {
        cartItems.innerHTML = `
            <div class="empty">
                <h3>Your cart is empty!</h3>
                <p>Start adding your favourite products.</p>
            </div>
        `;
    } else {

        cartItems.innerHTML = cart.map(item => {

            const product = products.find(p => p.id === item.id);

            return `
                <div class="cart-item">

                    <img src="${product.image}" alt="${product.name}">

                    <div class="cart-item-info">

                        <h4>${product.name}</h4>

                        <p>₹${product.price.toLocaleString("en-IN")}</p>

                        <div class="quantity">

                            <button onclick="changeQuantity(${product.id}, -1)">−</button>

                            <span>${item.quantity}</span>

                            <button onclick="changeQuantity(${product.id}, 1)">+</button>

                            <button class="remove"
                                onclick="removeFromCart(${product.id})">
                                Remove
                            </button>

                        </div>

                    </div>

                </div>
            `;

        }).join("");
    }

    const total = cart.reduce((sum, item) => {

        const product = products.find(p => p.id === item.id);

        return sum + product.price * item.quantity;

    }, 0);

    document.getElementById("cart-total").textContent =
        total.toLocaleString("en-IN");
}

// Change Quantity
function changeQuantity(id, change) {

    const item = cart.find(item => item.id === id);

    if (!item) return;

    item.quantity += change;

    if (item.quantity <= 0) {
        removeFromCart(id);
        return;
    }

    updateCart();
}

// Remove Product
function removeFromCart(id) {

    cart = cart.filter(item => item.id !== id);

    updateCart();
}

// Open / Close Cart
function toggleCart() {

    document.getElementById("cart-sidebar").classList.toggle("open");

    document.getElementById("overlay").classList.toggle("show");
}

// Checkout
function checkout() {

    if (cart.length === 0) {
        alert("Your cart is empty!");
        return;
    }

    alert("Thank you for shopping with Nova! This is a demo checkout.");

    cart = [];

    updateCart();

    toggleCart();
}

// Initial Render
displayProducts();
updateCart();