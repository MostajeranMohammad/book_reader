import fitz

def create_sample_pdf(output_path: str):
    doc = fitz.open()
    page = doc.new_page()

    text = """
Software Architecture in Practice

Chapter 1: What is Software Architecture?

Software architecture refers to the fundamental structures of a software system and the discipline of creating such structures and systems. Each structure comprises software elements, relations among them, and properties of both elements and relations.

Section 1.1: Microservices Architecture

Microservices are an architectural and organizational approach to software development where software is composed of small independent services that communicate over well-defined APIs. These services are owned by small, self-contained teams.

Key Advantages:
1. Loose Coupling: Services are independent of each other.
2. High Cohesion: Each microservice handles a single domain responsibility.
3. Scalability: Individual services can scale independently based on demand.

API Gateway Pattern:
An API gateway is an API management tool that sits between a client and a collection of backend services. It acts as a single point of entry for defined group of microservices.

Code Example:
```python
class ApiGateway:
    def route_request(self, path):
        if path.startswith("/users"):
            return "User Service Response"
        elif path.startswith("/orders"):
            return "Order Service Response"
        return "404 Not Found"
```
"""
    # Write text to PDF page
    rect = fitz.Rect(50, 50, 550, 750)
    page.insert_textbox(rect, text, fontsize=11, fontname="helv")
    doc.save(output_path)
    doc.close()
    print(f"Created sample PDF at {output_path}")

if __name__ == "__main__":
    create_sample_pdf("sample_architecture.pdf")
