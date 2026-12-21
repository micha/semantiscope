#include "components.hpp"
int main(int argc,char** argv){
  if(argc!=2){std::cerr<<"usage: native store|dml|bank\n";return 2;}
  return native::serve(argv[1],native::make);
}
