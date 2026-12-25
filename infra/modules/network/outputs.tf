output "vpc_id" {
  description = "The VPC id."
  value       = aws_vpc.main.id
}

output "vpc_cidr" {
  description = "The VPC CIDR block."
  value       = aws_vpc.main.cidr_block
}

output "public_subnet_ids" {
  description = "Public subnet ids (ALB lives here)."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "Private subnet ids (workers and web tasks live here, no public IPs)."
  value       = aws_subnet.private[*].id
}

output "endpoints_security_group_id" {
  description = "Security group that permits HTTPS to the interface endpoints."
  value       = aws_security_group.endpoints.id
}
