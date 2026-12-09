resource "aws_s3_bucket" "sandbox" {

  bucket = "${var.project_name}-sandbox-${var.environment}"

}